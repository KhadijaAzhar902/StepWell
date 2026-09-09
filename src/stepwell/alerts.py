"""Telling a team on Slack that an action needs a person."""

import logging
import uuid
from datetime import datetime, timedelta

import httpx
from sqlalchemy import ForeignKey, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from .engine.models import FINAL, Base, Run, Step, StepStatus, Team

log = logging.getLogger(__name__)

_RETRY_AFTER = [timedelta(minutes=m) for m in (1, 5, 15, 60, 240)]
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


async def send_due(
    sessions: async_sessionmaker[AsyncSession], http: httpx.AsyncClient, public_url: str
) -> int:
    """Send the alerts that are due. Returns how many were handled."""
    async with sessions.begin() as db:
        rows = await db.execute(
            select(Alert, Step, Run, Team.slack_webhook, func.now())
            .join(Step, Step.id == Alert.step_id)
            .join(Run, Run.id == Step.run_id)
            .join(Team, Team.id == Run.team_id)
            .where(Alert.next_try_at <= func.now())
            .order_by(Alert.next_try_at)
            .limit(50)
            .with_for_update(of=Alert, skip_locked=True)
        )
        due = [(a, step, run, webhook) for a, step, run, webhook, now in rows if _plan(a, now)]
    for alert, step, run, webhook in due:
        if webhook and step.status == alert.status and run.status not in FINAL:
            # Only names: Slack should not get customer data from the tool's input.
            need = _NEEDS[StepStatus(step.status)].format(tool=step.name)
            link = f"<{public_url}/{run.team_id}/runs/{run.id}|Open the run>"
            try:
                message = {"text": f"The agent *{run.agent_name}* {need}. {link}"}
                (await http.post(webhook, json=message)).raise_for_status()
            except httpx.HTTPError as error:
                # The address itself is a secret, so it must not reach the log.
                log.warning("alert for step %s failed: %s", step.id, type(error).__name__)
                continue
        async with sessions.begin() as db:
            (await db.get_one(Alert, (alert.step_id, alert.status))).next_try_at = None
    return len(due)


def _plan(alert: Alert, now: datetime) -> bool:
    """Set the next attempt first, so that a crash cannot cause a flood."""
    alert.attempts += 1
    more = alert.attempts <= len(_RETRY_AFTER)
    alert.next_try_at = now + _RETRY_AFTER[alert.attempts - 1] if more else None
    return True
