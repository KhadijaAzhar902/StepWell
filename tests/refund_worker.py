"""A real worker process for test_worker_crashes.py. The model is scripted."""

import random
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from stepwell_sdk import Agent, Context, ModelCall, ModelReply, Worker

LEDGER, NAME = sys.argv[1:]
agent = Agent("refunds", model="scripted")


@agent.tool(retry_safe=True)
def look() -> str:
    """Look something up."""
    return "found"


def write(event: str, key: str) -> None:
    # One file per event: unlike appending, creating a file is atomic everywhere.
    Path(LEDGER, f"{event}_{key}_{NAME}_{uuid.uuid4().hex}").touch()


@agent.tool()
def refund(context: Context) -> str:
    """Pay money out. The ledger is the outside world: it cannot be undone."""
    write("begin", context.idempotency_key)
    time.sleep(random.uniform(0, 0.2))  # noqa: S311
    write("paid", context.idempotency_key)
    time.sleep(random.uniform(0, 0.2))  # noqa: S311
    write("end", context.idempotency_key)
    return "refunded"


async def model(call: ModelCall) -> ModelReply:
    turns = sum(m["role"] == "assistant" for m in call.messages)
    content: list[dict[str, Any]] = [
        {"type": "tool_use", "id": uuid.uuid4().hex, "name": name, "input": {}}
        for name in ("look", "refund")
        if turns < 3
    ]
    return ModelReply("tool_use" if content else "end_turn", content)


Worker([agent], model=model, concurrency=4, poll_seconds=0.1).run()
