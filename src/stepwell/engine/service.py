"""Transactions around the rules: claiming, reporting and deciding."""

import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .models import Agent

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

            # That run finished or needs a person, so look for another.
