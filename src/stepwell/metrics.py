"""Numbers for Prometheus, served on a port of their own that stays private."""

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .alerts import Alert
from .engine.models import Run, RunStatus

registry = CollectorRegistry()

requests = Histogram(
    "stepwell_request_seconds",
    "Time to answer an HTTP request",
    ["method", "route", "status"],
    registry=registry,
)
steps = Counter(
    "stepwell_step_reports_total",
    "Results reported by workers",
    ["kind", "outcome"],
    registry=registry,
)
open_runs = Gauge("stepwell_open_runs", "Unfinished runs", ["status"], registry=registry)
longest_wait = Gauge(
    "stepwell_longest_wait_seconds",
    "How long the oldest run that is ready has waited for a worker",
    registry=registry,
)
late_alerts = Gauge(
    "stepwell_late_alerts", "Slack alerts that have failed at least once", registry=registry
)
job_failures = Counter(
    "stepwell_job_failures_total", "Background jobs that failed", ["job"], registry=registry
)


async def measure_queue(sessions: async_sessionmaker[AsyncSession]) -> None:
    """Every server reports the same numbers, so take the maximum, not the sum."""
    working = [RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.WAITING]
    async with sessions() as db:
        rows = await db.execute(
            select(Run.status, func.count()).where(Run.status.in_(working)).group_by(Run.status)
        )
        counts: dict[str, int] = {status: count for status, count in rows}
        wait = await db.scalar(
            select(func.extract("epoch", func.now() - func.min(Run.available_at))).where(
                Run.status.in_([RunStatus.QUEUED, RunStatus.RUNNING])
            )
        )
        late = await db.scalar(
            select(func.count()).where(Alert.attempts > 0, Alert.next_try_at.is_not(None))
        )
    for status in working:
        open_runs.labels(status).set(counts.get(status, 0))
    longest_wait.set(max(float(wait or 0), 0))
    late_alerts.set(late or 0)
