"""Telling a team on Slack that an action needs a person."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from .engine.models import Base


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
