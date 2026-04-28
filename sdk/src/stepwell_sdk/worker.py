"""Fetches steps from Stepwell and carries them out."""

import asyncio
import contextlib
import logging
import random
from collections.abc import AsyncIterator
from typing import Any

import httpx

log = logging.getLogger("stepwell")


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
