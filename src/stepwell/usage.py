"""What each team used, counted in the same transaction as the work itself."""

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import BigInteger, Date, ForeignKey, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from . import audit
from .engine.models import Base, Team

_COUNTERS = ("runs", "model_calls", "tool_calls", "input_tokens", "output_tokens")


class Usage(Base):
    """Totals for one day (UTC). Kept when the runs themselves are deleted."""

    __tablename__ = "usage"

    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(primary_key=True)
    agent_name: Mapped[str] = mapped_column(primary_key=True)
    runs: Mapped[int]
    model_calls: Mapped[int]
    tool_calls: Mapped[int]
    input_tokens: Mapped[int] = mapped_column(BigInteger)
    output_tokens: Mapped[int] = mapped_column(BigInteger)


@dataclass(frozen=True)
class Month:
    tokens: int
    limit: int | None
    days: list[Usage]

    @property
    def paused(self) -> bool:
        return self.limit is not None and self.tokens >= self.limit


_today = cast(func.timezone("UTC", func.now()), Date)
_this_month = Usage.day >= func.date_trunc("month", func.timezone("UTC", func.now()))


async def add(db: AsyncSession, team_id: uuid.UUID, agent_name: str, **amounts: int) -> None:
    values = dict.fromkeys(_COUNTERS, 0) | amounts
    await db.execute(
        insert(Usage)
        .values(team_id=team_id, day=_today, agent_name=agent_name, **values)
        .on_conflict_do_update(
            index_elements=["team_id", "day", "agent_name"],
            set_={name: getattr(Usage, name) + amount for name, amount in amounts.items()},
        )
    )


async def limit_reached(db: AsyncSession, team_id: uuid.UUID) -> bool:
    limit = await db.scalar(select(Team.monthly_token_limit).where(Team.id == team_id))
    return limit is not None and await _tokens(db, team_id) >= limit


async def this_month(sessions: async_sessionmaker[AsyncSession], team_id: uuid.UUID) -> Month:
    async with sessions() as db:
        days = await db.scalars(
            select(Usage)
            .where(Usage.team_id == team_id, _this_month)
            .order_by(Usage.day, Usage.agent_name)
        )
        limit = await db.scalar(select(Team.monthly_token_limit).where(Team.id == team_id))
        return Month(await _tokens(db, team_id), limit, list(days))


async def set_limit(
    sessions: async_sessionmaker[AsyncSession], team_id: uuid.UUID, limit: int | None, *, by: str
) -> None:
    async with sessions.begin() as db:
        team = await db.get_one(Team, team_id, with_for_update=True)
        audit.record(
            db, team_id, by, "limit.changed", team.name, old=team.monthly_token_limit, new=limit
        )
        team.monthly_token_limit = limit


async def _tokens(db: AsyncSession, team_id: uuid.UUID) -> int:
    total = func.sum(Usage.input_tokens + Usage.output_tokens)
    return int(await db.scalar(select(total).where(Usage.team_id == team_id, _this_month)) or 0)
