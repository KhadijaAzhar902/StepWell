"""The engine against a real PostgreSQL."""

import uuid
from typing import Any

from stepwell.engine.service import Engine


def tool(name: str, *, needs_approval: bool = False, retry_safe: bool = False) -> dict[str, Any]:
    return {"name": name, "needs_approval": needs_approval, "retry_safe": retry_safe}


async def register(engine: Engine, team: uuid.UUID, *tools: dict[str, Any]) -> uuid.UUID:
    agent = await engine.register_agent(
        team, name="refunds", model="m", instructions="", tools=list(tools), max_turns=20
    )
    return agent.id


async def test_registering_twice_keeps_one_version(engine: Engine, team: uuid.UUID) -> None:
    assert await register(engine, team, tool("a")) == await register(engine, team, tool("a"))
    assert await register(engine, team, tool("a")) != await register(engine, team, tool("b"))
