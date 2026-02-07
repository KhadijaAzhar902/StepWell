"""The engine against a real PostgreSQL."""

import asyncio
import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from stepwell import database
from stepwell.engine.rules import ConflictError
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


async def test_request_key_creates_one_run(engine: Engine, team: uuid.UUID) -> None:
    agent = await register(engine, team)
    runs = await asyncio.gather(
        *(engine.create_run(team, agent_id=agent, input="x", request_key="k") for _ in range(8))
    )
    assert len({r.id for r in runs}) == 1
    with pytest.raises(ConflictError):
        await engine.create_run(team, agent_id=agent, input="other", request_key="k")


async def test_each_run_goes_to_one_worker(engine: Engine, team: uuid.UUID) -> None:
    agent = await register(engine, team)
    for i in range(12):
        await engine.create_run(team, agent_id=agent, input=str(i))
    claimed = await asyncio.gather(*(engine.claim(team, [agent]) for _ in range(16)))
    ids = [w.run.id for w in claimed if w]
    assert len(ids) == len(set(ids)) == 12


async def test_migrations_match_the_models(db: AsyncEngine) -> None:
    from alembic import command

    async with db.begin() as c:
        await c.run_sync(lambda s: command.check(database.alembic_config(s)))
        await c.run_sync(lambda s: command.downgrade(database.alembic_config(s), "base"))
        await c.run_sync(lambda s: command.upgrade(database.alembic_config(s), "head"))
