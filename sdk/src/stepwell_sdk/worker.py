"""Fetches steps from Stepwell and carries them out."""

import asyncio
import contextlib
import logging
import os
import random
import signal
import uuid
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from .agent import Agent, Context, ToolError
from .models import Claude, Model, ModelCall, ModelError

log = logging.getLogger("stepwell")


class Worker:
    """Runs agents until told to stop.

    On SIGTERM or Ctrl+C it finishes the steps in progress and hands the runs
    back, so that another worker can continue them at once.
    """

    def __init__(
        self,
        agents: Sequence[Agent],
        *,
        url: str | None = None,
        api_key: str | None = None,
        model: Model | None = None,
        concurrency: int = 10,
        poll_seconds: float = 1.0,
    ) -> None:
        self._agents = {agent.name: agent for agent in agents}
        self._url = url or os.environ["STEPWELL_URL"]
        self._key = api_key or os.environ["STEPWELL_API_KEY"]
        self._model = model or Claude()
        self._concurrency, self._poll = concurrency, poll_seconds
        self._stopping = asyncio.Event()

    def run(self) -> None:
        """Work until the process is asked to stop."""
        asyncio.run(self._run_until_signalled())

    def stop(self) -> None:
        """Finish the steps in progress, then return from serve()."""
        self._stopping.set()

    async def serve(self) -> None:
        async with httpx.AsyncClient(
            base_url=self._url, headers={"Authorization": f"Bearer {self._key}"}, timeout=30
        ) as http:
            versions: list[str] = []
            for agent in self._agents.values():
                registered = await _send(
                    http, "PUT", f"/v1/agents/{agent.name}", agent.definition()
                )
                versions += registered["serves"]
            log.info("ready: %s", ", ".join(self._agents))
            async with asyncio.TaskGroup() as group:
                for _ in range(self._concurrency):
                    group.create_task(self._loop(http, versions))

    async def _run_until_signalled(self) -> None:
        loop = asyncio.get_running_loop()

        def stop(number: int, _: object) -> None:
            signal.signal(number, signal.SIG_DFL)  # a second signal stops at once
            loop.call_soon_threadsafe(self.stop)

        for name in (signal.SIGTERM, signal.SIGINT):
            signal.signal(name, stop)
        await self.serve()

    async def _loop(self, http: httpx.AsyncClient, versions: list[str]) -> None:
        while not self._stopping.is_set():
            lease = str(uuid.uuid4())
            body = {"lease_id": lease, "agent_ids": versions}
            work = await _send(http, "POST", "/v1/worker/claim", body)
            if work is None:
                wait = self._poll * random.uniform(0.5, 1.5)  # noqa: S311
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._stopping.wait(), wait)
            while work is not None:
                work = await self._carry_out(http, lease, work)

    async def _carry_out(
        self, http: httpx.AsyncClient, lease: str, work: dict[str, Any]
    ) -> dict[str, Any] | None:
        async with _heartbeat(http, lease, work):
            result = await self._attempt(work)
        body = {"lease_id": lease, "more": not self._stopping.is_set(), **_without_nul(result)}
        try:
            next_step: dict[str, Any] | None = await _send(
                http, "POST", f"/v1/worker/steps/{work['step_id']}/report", body
            )
        except _RefusedError as error:
            if error.status in (401, 403):
                raise
            log.warning("the result of step %s was refused: %s", work["step_id"], error)
            return None
        return next_step

    async def _attempt(self, work: dict[str, Any]) -> dict[str, Any]:
        try:
            if work["kind"] == "model":
                reply = await self._model(ModelCall(**work["model_call"]))
                return {
                    "outcome": "succeeded",
                    "output": {"stop_reason": reply.stop_reason, "content": reply.content},
                    "input_tokens": reply.input_tokens,
                    "output_tokens": reply.output_tokens,
                }
            tool = self._agents[work["agent_name"]].tools.get(work["name"])
            if tool is None:
                raise ToolError("This tool is no longer available.")
            context = Context(work["run_id"], work["step_id"], work["attempt"])
            content = await tool.call(context, work["input"])
            return {"outcome": "succeeded", "output": {"content": content}}
        except (ToolError, ModelError) as error:
            return {"outcome": "failed", "error": _describe(error)}
        except Exception as error:
            log.exception("%s failed", work["name"])
            return {"outcome": "uncertain", "error": f"{type(error).__name__}: {_describe(error)}"}


class _RefusedError(Exception):
    def __init__(self, response: httpx.Response) -> None:
        super().__init__(f"Stepwell answered {response.status_code}: {response.text[:500]}")
        self.status = response.status_code


async def _send(http: httpx.AsyncClient, method: str, path: str, body: dict[str, Any]) -> Any:
    """Send until there is an answer. Every request here is safe to repeat."""
    delay = 0.2
    while True:
        try:
            response = await http.request(method, path, json=body)
            if response.is_success:
                return response.json()
            if response.status_code < 500 and response.status_code not in (408, 429):
                raise _RefusedError(response)
            problem = f"status {response.status_code}"
        except httpx.TransportError as error:
            problem = repr(error)
        log.warning("Stepwell is unreachable (%s), trying again", problem)
        await asyncio.sleep(delay * random.uniform(0.5, 1.5))  # noqa: S311
        delay = min(delay * 2, 10)


@contextlib.asynccontextmanager
async def _heartbeat(
    http: httpx.AsyncClient, lease: str, work: dict[str, Any]
) -> AsyncIterator[None]:
    async def beat() -> None:
        while True:
            await asyncio.sleep(work["lease_seconds"] / 3)
            path = f"/v1/worker/runs/{work['run_id']}/heartbeat"
            if not (await _send(http, "POST", path, {"lease_id": lease}))["held"]:
                # Interrupting an action would only add doubt, so let it finish.
                log.warning("run %s was taken over or cancelled", work["run_id"])
                return

    task = asyncio.create_task(beat())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, _RefusedError):
            await task


def _describe(error: Exception) -> str:
    return (str(error) or type(error).__name__)[:10_000]


def _without_nul(value: Any) -> Any:
    """PostgreSQL cannot store NUL characters, so drop them."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, list):
        return [_without_nul(v) for v in value]
    if isinstance(value, dict):
        return {_without_nul(k): _without_nul(v) for k, v in value.items()}
    return value
