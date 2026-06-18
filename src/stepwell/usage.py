"""What each team used, counted in the same transaction as the work itself."""

import uuid
from datetime import date

from sqlalchemy import BigInteger, Date, ForeignKey, cast, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from .engine.models import Base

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
