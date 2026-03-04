"""Creating and checking API keys."""

import hashlib
import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .engine.models import ApiKey, KeyScope, Team


def _hash(key: str) -> bytes:
    # Keys are long and random, so a slow password hash would add nothing.
    return hashlib.sha256(key.encode()).digest()


async def create_team(sessions: async_sessionmaker[AsyncSession], name: str) -> uuid.UUID:
    async with sessions.begin() as db:
        team = Team(id=uuid.uuid7(), name=name)
        db.add(team)
        return team.id


async def create_key(
    sessions: async_sessionmaker[AsyncSession], team_id: uuid.UUID, name: str, scope: KeyScope
) -> str:
    """Return a new key. Only its hash is stored, so it cannot be shown again."""
    key = f"sw_{scope}_{secrets.token_urlsafe(32)}"
    async with sessions.begin() as db:
        db.add(ApiKey(team_id=team_id, name=name, scope=scope, key_hash=_hash(key)))
    return key


async def find_key(sessions: async_sessionmaker[AsyncSession], key: str) -> ApiKey | None:
    async with sessions() as db:
        found: ApiKey | None = await db.scalar(
            select(ApiKey).where(ApiKey.key_hash == _hash(key), ApiKey.revoked_at.is_(None))
        )
        return found
