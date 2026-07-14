"""Deleting what is no longer needed."""

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .accounts.models import Attempts, Invitation, Session
from .engine.models import Run, Team

_BATCH = 500


async def clean_up(sessions: async_sessionmaker[AsyncSession]) -> int:
    """Delete expired sign-in data, and runs older than their team wants to keep.

    Returns how many runs were deleted. Usage totals and the audit log stay.
    """
    async with sessions.begin() as db:
        await db.execute(delete(Session).where(Session.expires_at <= func.now()))
        await db.execute(delete(Invitation).where(Invitation.expires_at <= func.now()))
        await db.execute(delete(Attempts).where(Attempts.resets_at <= func.now()))
    deleted = 0
    while True:
        old = (
            select(Run.id)
            .join(Team, Team.id == Run.team_id)
            .where(Run.finished_at < func.now() - func.make_interval(0, 0, 0, Team.retention_days))
            .limit(_BATCH)
            .with_for_update(of=Run, skip_locked=True)
        )
        async with sessions.begin() as db:
            gone = await db.scalars(delete(Run).where(Run.id.in_(old)).returning(Run.id))
            count = len(gone.all())
        deleted += count
        if count < _BATCH:
            return deleted
