"""API keys, which programs use to sign in."""

import hashlib
import secrets
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .. import audit
from ..engine.models import ApiKey, KeyScope
from ..errors import NotFoundError


def hash_token(token: str) -> bytes:
    # Tokens are long and random, so a slow password hash would add nothing.
    return hashlib.sha256(token.encode()).digest()


async def create_key(
    sessions: async_sessionmaker[AsyncSession],
    team_id: uuid.UUID,
    name: str,
    scope: KeyScope,
    *,
    by: str,
) -> tuple[ApiKey, str]:
    """Return a new key. Only its hash is stored, so it cannot be shown again."""
    secret = f"sw_{scope}_{secrets.token_urlsafe(32)}"
    async with sessions.begin() as db:
        key = ApiKey(
            id=uuid.uuid7(), team_id=team_id, name=name, scope=scope, key_hash=hash_token(secret)
        )
        db.add(key)
        audit.record(db, team_id, by, "key.created", name, scope=scope)
        await db.flush()
        return key, secret


async def find_key(sessions: async_sessionmaker[AsyncSession], secret: str) -> ApiKey | None:
    async with sessions() as db:
        # Runs on every request, and a single query needs no transaction around it.
        await db.connection(execution_options={"isolation_level": "AUTOCOMMIT"})
        found: ApiKey | None = await db.scalar(
            select(ApiKey).where(ApiKey.key_hash == hash_token(secret), ApiKey.revoked_at.is_(None))
        )
        return found


async def list_keys(sessions: async_sessionmaker[AsyncSession], team_id: uuid.UUID) -> list[ApiKey]:
    async with sessions() as db:
        return list(
            await db.scalars(
                select(ApiKey)
                .where(ApiKey.team_id == team_id, ApiKey.revoked_at.is_(None))
                .order_by(ApiKey.id)
            )
        )


async def revoke_key(
    sessions: async_sessionmaker[AsyncSession], team_id: uuid.UUID, key_id: uuid.UUID, *, by: str
) -> None:
    async with sessions.begin() as db:
        key = await db.get(ApiKey, key_id, with_for_update=True)
        if key is None or key.team_id != team_id or key.revoked_at is not None:
            raise NotFoundError
        key.revoked_at = func.now()
        audit.record(db, team_id, by, "key.revoked", key.name, scope=key.scope)
