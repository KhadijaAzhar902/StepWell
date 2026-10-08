"""Transactions around the rules: claiming, reporting and deciding."""

import hashlib
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .. import alerts, audit, metrics, usage
from ..errors import ConflictError, NotFoundError
from . import rules
from .models import FINAL, SETTLED, Agent, Run, RunStatus, Step, StepKind, StepStatus

LEASE = timedelta(seconds=60)


@dataclass(frozen=True)
class Work:
    """One step for a worker to carry out."""

    run: Run
    agent: Agent
    step: Step
    messages: list[dict[str, Any]] | None  # only for model calls


class Engine:
    """Every method is one transaction, limited to one team."""

    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], lease: timedelta = LEASE
    ) -> None:
        self._sessions = sessions
        self.lease = lease

    async def register_agent(
        self,
        team_id: uuid.UUID,
        *,
        name: str,
        model: str,
        instructions: str,
        tools: list[dict[str, Any]],
        max_turns: int,
    ) -> Agent:
        """Store an agent version and make it the one that new runs use."""
        settings = {
            "model": model,
            "instructions": instructions,
            "tools": tools,
            "max_turns": max_turns,
        }
        digest = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
        async with self._sessions.begin() as db:
            now = await _now(db)
            values = {"team_id": team_id, "name": name, "digest": digest, **settings}
            agent = await db.scalars(
                insert(Agent)
                .values(id=uuid.uuid7(), registered_at=now, **values)
                .on_conflict_do_update(
                    index_elements=["team_id", "name", "digest"], set_={"registered_at": now}
                )
                .returning(Agent)
            )
            return agent.one()

    async def served_by(self, agent: Agent) -> list[uuid.UUID]:
        """The versions that a worker running this one can also carry out.

        A run keeps the version it began with, so after a deployment the new
        workers must finish the old runs. They can, unless a tool was removed.
        """
        async with self._sessions() as db:
            versions = await db.scalars(
                select(Agent)
                .where(Agent.team_id == agent.team_id, Agent.name == agent.name)
                .order_by(Agent.registered_at.desc())
                .limit(100)
            )
            tools = {t["name"] for t in agent.tools}
            return [v.id for v in versions if tools >= {t["name"] for t in v.tools}]

    async def create_run(
        self,
        team_id: uuid.UUID,
        *,
        agent: str,
        input: str,
        request_key: str | None = None,
    ) -> Run:
        """Queue a run. Repeating a request key returns the first run."""
        async with self._sessions.begin() as db:
            version = await db.scalar(
                select(Agent.id)
                .where(Agent.team_id == team_id, Agent.name == agent)
                .order_by(Agent.registered_at.desc(), Agent.id.desc())
                .limit(1)
            )
            if version is None:
                raise NotFoundError
            now = await _now(db)
            run_id = await db.scalar(
                insert(Run)
                .values(
                    id=uuid.uuid7(),
                    team_id=team_id,
                    agent_id=version,
                    agent_name=agent,
                    input=input,
                    request_key=request_key,
                    status=RunStatus.QUEUED,
                    available_at=now,
                    created_at=now,
                )
                .on_conflict_do_nothing(index_elements=["team_id", "request_key"])
                .returning(Run.id)
            )
            found = Run.id == run_id if run_id else Run.request_key == request_key
            run = (await db.scalars(select(Run).where(Run.team_id == team_id, found))).one()
            if run_id:
                await usage.add(db, team_id, agent, runs=1)
            if (run.agent_name, run.input) != (agent, input):
                raise ConflictError("this request key was used for a different run")
            return run

    async def claim(
        self, team_id: uuid.UUID, agent_ids: Sequence[uuid.UUID], lease_id: uuid.UUID
    ) -> Work | None:
        """Give a worker the next step of the run that has waited longest.

        A team that has used up its monthly limit gets nothing until next month
        or until the limit is raised. Its runs wait where they are.

        The worker chooses the lease id. If the reply is lost, asking again with
        the same id returns the same step instead of leaving it in doubt.
        """
        await self._note_seen(team_id, agent_ids)
        async with self._sessions.begin() as db:
            held = await db.scalar(
                select(Run)
                .where(Run.team_id == team_id, Run.lease_id == lease_id)
                .with_for_update()
            )
            if held is not None:
                return await self._current(db, held, lease_id, await _now(db))
        while True:
            async with self._sessions.begin() as db:
                if await usage.limit_reached(db, team_id):
                    return None
                now = await _now(db)
                run = await db.scalar(
                    select(Run)
                    .where(
                        Run.team_id == team_id,
                        Run.agent_id.in_(agent_ids),
                        Run.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]),
                        Run.available_at <= now,
                    )
                    .order_by(Run.available_at, Run.id)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
                if run is None:
                    return None
                agent, steps = await _load(db, run)
                rules.recover(steps, agent, now)
                run.status, run.lease_id = RunStatus.RUNNING, lease_id
                work = await self._advance(db, run, agent, steps, now)
                if work is not None:
                    return work
            # That run finished or needs a person, so look for another.

    async def report(
        self,
        team_id: uuid.UUID,
        step_id: uuid.UUID,
        lease_id: uuid.UUID,
        outcome: rules.Outcome,
        *,
        output: dict[str, Any] | None = None,
        error: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        more: bool = True,
    ) -> Work | None:
        """Record a result and, if the worker still holds the run, give it more.

        Repeating a report is harmless and returns the same next step. A worker
        that is shutting down passes more=False to hand the run back.
        """
        async with self._sessions.begin() as db:
            run, step = await _lock_step(db, team_id, step_id)
            now = await _now(db)
            if step.status in SETTLED and step.lease_id == lease_id:
                return await self._current(db, run, lease_id, now)
            agent, steps = await _load(db, run)
            carry_on = rules.report(
                run, step, agent, lease_id, outcome, now, output=output, error=error
            )
            step.input_tokens += input_tokens
            step.output_tokens += output_tokens
            metrics.steps.labels(step.kind, outcome).inc()
            await usage.add(
                db,
                team_id,
                run.agent_name,
                model_calls=int(step.kind == StepKind.MODEL),
                tool_calls=int(step.kind == StepKind.TOOL),
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
            if not carry_on:
                return None
            pause = not more or await usage.limit_reached(db, team_id)
            return await self._advance(db, run, agent, steps, now, pause=pause)

    async def heartbeat(self, team_id: uuid.UUID, run_id: uuid.UUID, lease_id: uuid.UUID) -> bool:
        """Keep a lease alive. False means the worker must stop."""
        async with self._sessions.begin() as db:
            run = await _lock_run(db, team_id, run_id)
            if run.lease_id != lease_id:
                return False
            run.available_at = await _now(db) + self.lease
            return True

    async def decide(
        self, team_id: uuid.UUID, step_id: uuid.UUID, *, approve: bool, by: str, note: str | None
    ) -> Step:
        async with self._sessions.begin() as db:
            run, step = await _lock_step(db, team_id, step_id)
            rules.decide(run, step, approve=approve, by=by, note=note, now=await _now(db))
            action = "step.approved" if approve else "step.declined"
            audit.record(db, team_id, by, action, step.id, tool=step.name, note=note)
            return step

    async def resolve(
        self,
        team_id: uuid.UUID,
        step_id: uuid.UUID,
        resolution: rules.Resolution,
        *,
        by: str,
        note: str | None,
        content: str | None,
    ) -> Step:
        async with self._sessions.begin() as db:
            run, step = await _lock_step(db, team_id, step_id)
            now = await _now(db)
            rules.resolve(run, step, resolution, by=by, note=note, content=content, now=now)
            audit.record(
                db,
                team_id,
                by,
                "step.resolved",
                step.id,
                tool=step.name,
                answer=resolution,
                note=note,
            )
            return step

    async def cancel(self, team_id: uuid.UUID, run_id: uuid.UUID, *, by: str) -> Run:
        async with self._sessions.begin() as db:
            run = await _lock_run(db, team_id, run_id)
            rules.cancel(run, await _now(db))
            audit.record(db, team_id, by, "run.cancelled", run_id)
            return run

    async def retry(self, team_id: uuid.UUID, run_id: uuid.UUID, *, by: str) -> Run:
        async with self._sessions.begin() as db:
            run = await _lock_run(db, team_id, run_id)
            rules.retry(run, await _steps(db, run), await _now(db))
            audit.record(db, team_id, by, "run.retried", run_id)
            return run

    async def list_agents(self, team_id: uuid.UUID) -> list[Agent]:
        """The version of each agent that new runs use."""
        async with self._sessions() as db:
            return list(
                await db.scalars(
                    select(Agent)
                    .where(Agent.team_id == team_id)
                    .ext(distinct_on(Agent.name))
                    .order_by(Agent.name, Agent.registered_at.desc(), Agent.id.desc())
                )
            )

    async def get_run(self, team_id: uuid.UUID, run_id: uuid.UUID) -> tuple[Run, list[Step]]:
        async with self._sessions() as db:
            run = await db.get(Run, run_id)
            if run is None or run.team_id != team_id:
                raise NotFoundError
            return run, await _steps(db, run)

    async def list_runs(
        self,
        team_id: uuid.UUID,
        *,
        limit: int,
        before: uuid.UUID | None = None,
        status: RunStatus | None = None,
        agent: str | None = None,
    ) -> list[Run]:
        """Newest first. Pass the last id seen to get the next page."""
        query = select(Run).where(Run.team_id == team_id).order_by(Run.id.desc()).limit(limit)
        if before is not None:
            query = query.where(Run.id < before)
        if status is not None:
            query = query.where(Run.status == status)
        if agent is not None:
            query = query.where(Run.agent_name == agent)
        async with self._sessions() as db:
            return list(await db.scalars(query))

    async def inbox(self, team_id: uuid.UUID) -> list[tuple[Step, Run]]:
        """Actions that need a person, longest waiting first."""
        async with self._sessions() as db:
            rows = await db.execute(
                select(Step, Run)
                .join(Run, Run.id == Step.run_id)
                .where(
                    Run.team_id == team_id,
                    Run.status.not_in(FINAL),
                    or_(
                        Step.status == StepStatus.AWAITING_APPROVAL,
                        Step.status == StepStatus.UNKNOWN,
                    ),
                )
                .order_by(Step.id)
                .limit(200)
            )
            return [(step, run) for step, run in rows]

    async def _note_seen(self, team_id: uuid.UUID, agent_ids: Sequence[uuid.UUID]) -> None:
        """Lets people see that a worker is connected, without a write per request."""
        stale = (
            select(Agent.id)
            .where(
                Agent.team_id == team_id,
                Agent.id.in_(agent_ids),
                or_(
                    Agent.last_seen_at.is_(None),
                    Agent.last_seen_at < func.now() - timedelta(seconds=20),
                ),
            )
            .with_for_update(skip_locked=True)
        )
        async with self._sessions.begin() as db:
            await db.execute(
                update(Agent).where(Agent.id.in_(stale)).values(last_seen_at=func.now())
            )

    async def _advance(
        self,
        db: AsyncSession,
        run: Run,
        agent: Agent,
        steps: list[Step],
        now: datetime,
        *,
        pause: bool = False,
    ) -> Work | None:
        known = len(steps)
        step = rules.advance(run, steps, agent, now, pause=pause)
        db.add_all(steps[known:])
        if run.status == RunStatus.WAITING:
            await alerts.queue(db, steps, now)
        return self._work(run, agent, steps, step, now) if step else None

    async def _current(
        self, db: AsyncSession, run: Run, lease_id: uuid.UUID, now: datetime
    ) -> Work | None:
        """The step this lease is already carrying out."""
        agent, steps = await _load(db, run)
        for step in steps:
            if step.status == StepStatus.STARTED and step.lease_id == lease_id == run.lease_id:
                return self._work(run, agent, steps, step, now)
        return None

    def _work(self, run: Run, agent: Agent, steps: list[Step], step: Step, now: datetime) -> Work:
        run.available_at = now + self.lease
        messages = rules.conversation(run, steps) if step.kind == StepKind.MODEL else None
        return Work(run, agent, step, messages)


async def _now(db: AsyncSession) -> datetime:
    """The database's clock, so that servers need not agree on the time."""
    now = await db.scalar(select(func.clock_timestamp()))
    assert isinstance(now, datetime)  # noqa: S101
    return now


async def _steps(db: AsyncSession, run: Run) -> list[Step]:
    return list(await db.scalars(select(Step).where(Step.run_id == run.id).order_by(Step.seq)))


async def _load(db: AsyncSession, run: Run) -> tuple[Agent, list[Step]]:
    return await db.get_one(Agent, run.agent_id), await _steps(db, run)


async def _lock_run(db: AsyncSession, team_id: uuid.UUID, run_id: uuid.UUID) -> Run:
    run = await db.scalar(
        select(Run).where(Run.id == run_id, Run.team_id == team_id).with_for_update()
    )
    if run is None:
        raise NotFoundError
    return run


async def _lock_step(db: AsyncSession, team_id: uuid.UUID, step_id: uuid.UUID) -> tuple[Run, Step]:
    """Lock the run, which guards all of its steps, then read the step."""
    run_id = await db.scalar(select(Step.run_id).where(Step.id == step_id))
    if run_id is None:
        raise NotFoundError
    run = await _lock_run(db, team_id, run_id)
    return run, await db.get_one(Step, step_id)
