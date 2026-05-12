"""The audit log: who did what, written in the same transaction as the change."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from .engine.models import Base


class AuditEntry(Base):
    __tablename__ = "audit_log"
    __table_args__ = (Index("audit_log_recent", "team_id", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid7)
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"))
    actor: Mapped[str]
    action: Mapped[str]
    target: Mapped[str]
    details: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


def record(
    db: AsyncSession, team_id: uuid.UUID, actor: str, action: str, target: object, **details: Any
) -> None:
    db.add(
        AuditEntry(team_id=team_id, actor=actor, action=action, target=str(target), details=details)
    )


async def recent(
    sessions: async_sessionmaker[AsyncSession],
    team_id: uuid.UUID,
    *,
    limit: int,
    before: uuid.UUID | None = None,
) -> list[AuditEntry]:
    """Newest first. Pass the last id seen to get the next page."""
    query = select(AuditEntry).where(AuditEntry.team_id == team_id)
    if before is not None:
        query = query.where(AuditEntry.id < before)
    async with sessions() as db:
        return list(await db.scalars(query.order_by(AuditEntry.id.desc()).limit(limit)))
