"""Settings that a team's admins can change."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .. import audit
from ..engine.models import Team

_SECRET = {"slack_webhook"}


async def get(sessions: async_sessionmaker[AsyncSession], team_id: uuid.UUID) -> Team:
    async with sessions() as db:
        return await db.get_one(Team, team_id)


async def change(
    sessions: async_sessionmaker[AsyncSession],
    team_id: uuid.UUID,
    changes: dict[str, Any],
    *,
    by: str,
) -> Team:
    async with sessions.begin() as db:
        team = await db.get_one(Team, team_id, with_for_update=True)
        for name, new in changes.items():
            old = getattr(team, name)
            if old == new:
                continue
            setattr(team, name, new)
            shown = {} if name in _SECRET else {"old": old, "new": new}
            audit.record(db, team_id, by, "setting.changed", name, **shown)
        return team
