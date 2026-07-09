"""Telling a team on Slack that an action needs a person."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from .engine.models import Base, Step, StepStatus

_NEEDS = {
    StepStatus.AWAITING_APPROVAL: "wants to use *{tool}* and needs your approval",
    StepStatus.UNKNOWN: "may or may not have finished *{tool}*. Please check what happened",
}


class Alert(Base):
    """A message still to be sent, saved together with the step it is about."""

    __tablename__ = "alerts"

    step_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("steps.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(primary_key=True)
    attempts: Mapped[int] = mapped_column(default=0)
    # Empty once it was sent or given up on.
    next_try_at: Mapped[datetime | None] = mapped_column(index=True)


async def queue(db: AsyncSession, steps: list[Step], now: datetime) -> None:
    """Queue one alert for each step that needs a person."""
    for step in steps:
        if step.status in _NEEDS:
            await db.flush()
            await db.execute(
                insert(Alert)
                .values(step_id=step.id, status=step.status, attempts=0, next_try_at=now)
                .on_conflict_do_nothing()
            )
