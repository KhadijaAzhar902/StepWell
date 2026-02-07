"""Transactions around the rules: claiming, reporting and deciding."""

import hashlib
import json
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from . import rules
from .models import Agent, Run, RunStatus

LEASE = timedelta(seconds=60)


class NotFoundError(Exception):
    """It does not exist, or belongs to another team."""


class Engine:
    """Every method is one transaction, limited to one team."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def register_agent(
        self,
        team_id: uuid.UUID,
        *,
        name: str,
        model: str,
        instructions: str,
        tools: list[dict[str, Any]],
        max_turns: int,
    ) -> Agent:
        """Store an agent. Registering identical settings again changes nothing."""
        settings = {
            "model": model,
            "instructions": instructions,
            "tools": tools,
            "max_turns": max_turns,
        }
        digest = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
        async with self._sessions.begin() as db:
            await db.execute(
                insert(Agent)
                .values(id=uuid.uuid7(), team_id=team_id, name=name, digest=digest, **settings)
                .on_conflict_do_nothing(index_elements=["team_id", "name", "digest"])
            )
            agent = await db.scalar(
                select(Agent).where(
                    Agent.team_id == team_id, Agent.name == name, Agent.digest == digest
                )
            )
            assert agent is not None  # noqa: S101 - inserted or already there
            return agent

    async def create_run(
        self,
        team_id: uuid.UUID,
        *,
        agent_id: uuid.UUID,
        input: str,
        request_key: str | None = None,
    ) -> Run:
        """Queue a run. Repeating a request key returns the first run."""
        async with self._sessions.begin() as db:
            agent = await db.get(Agent, agent_id)
            if agent is None or agent.team_id != team_id:
                raise NotFoundError
            now = await _now(db)
            run_id = await db.scalar(
                insert(Run)
                .values(
                    id=uuid.uuid7(),
                    team_id=team_id,
                    agent_id=agent_id,
                    input=input,
                    request_key=request_key,
                    status=RunStatus.QUEUED,
                    available_at=now,
                    created_at=now,
                )
                .on_conflict_do_nothing(index_elements=["team_id", "request_key"])
                .returning(Run.id)
            )
            found = Run.id == run_id if run_id else Run.request_key == request_key
            run = (await db.scalars(select(Run).where(Run.team_id == team_id, found))).one()
            if (run.agent_id, run.input) != (agent_id, input):
                raise rules.ConflictError("this request key was used for a different run")
            return run

            # That run finished or needs a person, so look for another.


async def _now(db: AsyncSession) -> datetime:
    """The database's clock, so that servers need not agree on the time."""
    now = await db.scalar(select(func.clock_timestamp()))
    assert isinstance(now, datetime)  # noqa: S101
    return now
