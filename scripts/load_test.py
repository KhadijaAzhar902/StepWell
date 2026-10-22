"""Measure how many steps a second a running server can hand out and record.

    STEPWELL_URL=... STEPWELL_API_KEY=<worker key> STEPWELL_MANAGE_KEY=<manage key> \
        uv run scripts/load_test.py --workers 50 --seconds 30

The model and the tool answer at once, so the result is the cost of Stepwell itself.
"""

import argparse
import asyncio
import os
import statistics
import time
import uuid
from typing import Any

import httpx

TURNS = 5
AGENT = {
    "model": "none",
    "tools": [
        {
            "name": "noop",
            "description": "Does nothing",
            "input_schema": {"type": "object"},
            "retry_safe": True,
        }
    ],
}


def answer(work: dict[str, Any]) -> dict[str, Any]:
    if work["kind"] == "tool":
        return {"content": "x" * 500}
    turns = sum(m["role"] == "assistant" for m in work["model_call"]["messages"])
    text = {"type": "text", "text": "y" * 500}
    if turns == TURNS:
        return {"stop_reason": "end_turn", "content": [text]}
    call = {"type": "tool_use", "id": uuid.uuid4().hex, "name": "noop", "input": {}}
    return {"stop_reason": "tool_use", "content": [text, call]}


async def main(workers: int, seconds: float) -> None:
    def client(key: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=os.environ["STEPWELL_URL"],
            headers={"Authorization": f"Bearer {os.environ[key]}"},
            timeout=30,
            limits=httpx.Limits(max_connections=workers),
        )

    times: list[float] = []
    refused = finished = 0

    async def send(http: httpx.AsyncClient, path: str, body: dict[str, Any]) -> Any:
        nonlocal refused
        while True:
            start = time.perf_counter()
            r = await http.post(path, json=body)
            if r.status_code != 429:
                times.append(time.perf_counter() - start)
                return r.raise_for_status().json()
            refused += 1
            await asyncio.sleep(0.1)

    async def work_until(http: httpx.AsyncClient, manage: httpx.AsyncClient, end: float) -> None:
        nonlocal finished
        agents = (await http.put("/v1/agents/load-test", json=AGENT)).json()["serves"]
        while time.perf_counter() < end:
            await send(manage, "/v1/runs", {"agent": "load-test", "input": "go"})
            lease = str(uuid.uuid4())
            work = await send(http, "/v1/worker/claim", {"lease_id": lease, "agent_ids": agents})
            while work:
                body = {
                    "lease_id": lease,
                    "outcome": "succeeded",
                    "output": answer(work),
                    "more": True,
                }
                work = await send(http, f"/v1/worker/steps/{work['step_id']}/report", body)
            finished += 1

    async with client("STEPWELL_API_KEY") as http, client("STEPWELL_MANAGE_KEY") as manage:
        start = time.perf_counter()
        await asyncio.gather(*(work_until(http, manage, start + seconds) for _ in range(workers)))
        took = time.perf_counter() - start

    cuts = statistics.quantiles(times, n=100)
    print(f"{finished * (2 * TURNS + 1) / took:.0f} steps/s, {finished / took:.1f} runs/s")
    print(f"{len(times) / took:.0f} requests/s, {refused} refused by the rate limit")
    print(
        f"latency p50 {cuts[49] * 1000:.0f} ms, p95 {cuts[94] * 1000:.0f} ms, "
        f"p99 {cuts[98] * 1000:.0f} ms"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=50)
    parser.add_argument("--seconds", type=float, default=30)
    options = parser.parse_args()
    asyncio.run(main(options.workers, options.seconds))
