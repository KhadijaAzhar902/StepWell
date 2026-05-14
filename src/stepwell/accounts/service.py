"""Signing up, signing in and managing a team."""

from datetime import datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..errors import SlowDownError
from .models import Attempts
from .passwords import Passwords

_ATTEMPT_WINDOW = timedelta(minutes=15)


class Accounts:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._passwords = Passwords()

    async def _count_attempt(self, key: str, limit: int) -> None:
        async with self._sessions.begin() as db:
            now = await _now(db)
            resets_at = now + _ATTEMPT_WINDOW
            expired = Attempts.resets_at <= now
            count = await db.scalar(
                insert(Attempts)
                .values(key=key, count=1, resets_at=resets_at)
                .on_conflict_do_update(
                    index_elements=["key"],
                    set_={
                        "count": case((expired, 1), else_=Attempts.count + 1),
                        "resets_at": case((expired, resets_at), else_=Attempts.resets_at),
                    },
                )
                .returning(Attempts.count)
            )
        if count is None or count > limit:
            raise SlowDownError("Too many attempts. Try again in 15 minutes.")


async def _now(db: AsyncSession) -> datetime:
    now = await db.scalar(select(func.now()))
    assert isinstance(now, datetime)  # noqa: S101
    return now
