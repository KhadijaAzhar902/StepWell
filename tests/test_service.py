"""The engine against a real PostgreSQL."""

import asyncio
import random
import uuid
from collections import Counter
from typing import Any

import pytest
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from stepwell import database
from stepwell.engine.models import Run, RunStatus, Step, StepStatus
from stepwell.engine.rules import Outcome, Resolution
from stepwell.engine.service import Engine, Work
from stepwell.errors import ConflictError, NotFoundError


def tool(name: str, *, needs_approval: bool = False, retry_safe: bool = False) -> dict[str, Any]:
    return {"name": name, "needs_approval": needs_approval, "retry_safe": retry_safe}


async def register(engine: Engine, team: uuid.UUID, *tools: dict[str, Any]) -> uuid.UUID:
    agent = await engine.register_agent(
        team, name="refunds", model="m", instructions="", tools=list(tools), max_turns=20
    )
    return agent.id


async def expire_leases(db: AsyncEngine) -> None:
    async with db.begin() as c:
        await c.execute(update(Run).values(available_at=text("now() - interval '1 second'")))


def lease(work: Work) -> uuid.UUID:
    assert work.step.lease_id is not None
    return work.step.lease_id


async def test_registering_twice_keeps_one_version(engine: Engine, team: uuid.UUID) -> None:
    assert await register(engine, team, tool("a")) == await register(engine, team, tool("a"))
    assert await register(engine, team, tool("a")) != await register(engine, team, tool("b"))


async def test_new_runs_use_the_version_registered_last(engine: Engine, team: uuid.UUID) -> None:
    async def version() -> uuid.UUID:
        return (await engine.create_run(team, agent="refunds", input="x")).agent_id

    old = await register(engine, team, tool("a"))
    assert await version() == old
    new = await register(engine, team, tool("a"), tool("b"))
    assert await version() == new
    await register(engine, team, tool("a"))
    assert await version() == old, "rolling back must bring the old version back"


async def test_new_workers_finish_old_runs(engine: Engine, team: uuid.UUID) -> None:
    async def served(*tools: str) -> set[uuid.UUID]:
        agent = await engine.register_agent(
            team,
            name="refunds",
            model="m",
            instructions="",
            tools=[tool(t) for t in tools],
            max_turns=20,
        )
        ids = await engine.served_by(agent)
        assert agent.id in ids
        return set(ids)

    only_a = await served("a")
    both = await served("a", "b")
    assert only_a < both, "the old runs need only tools the new worker has"
    assert not only_a & await served("b"), "a worker without the tool must leave them alone"


async def test_request_key_creates_one_run(engine: Engine, team: uuid.UUID) -> None:
    await register(engine, team)
    runs = await asyncio.gather(
        *(engine.create_run(team, agent="refunds", input="x", request_key="k") for _ in range(8))
    )
    assert len({r.id for r in runs}) == 1
    with pytest.raises(ConflictError):
        await engine.create_run(team, agent="refunds", input="other", request_key="k")


async def test_each_run_goes_to_one_worker(engine: Engine, team: uuid.UUID) -> None:
    agent = await register(engine, team)
    for i in range(12):
        await engine.create_run(team, agent="refunds", input=str(i))
    claimed = await asyncio.gather(*(engine.claim(team, [agent], uuid.uuid7()) for _ in range(16)))
    ids = [w.run.id for w in claimed if w]
    assert len(ids) == len(set(ids)) == 12


async def test_teams_cannot_see_each_other(engine: Engine, team: uuid.UUID) -> None:
    agent = await register(engine, team)
    run = await engine.create_run(team, agent="refunds", input="x")
    work = await engine.claim(team, [agent], uuid.uuid7())
    assert work is not None
    other = uuid.uuid7()
    assert await engine.claim(other, [agent], uuid.uuid7()) is None
    assert await engine.list_runs(other, limit=10) == []
    for attempt in (
        engine.get_run(other, run.id),
        engine.cancel(other, run.id, by="x"),
        engine.create_run(other, agent="refunds", input="x"),
        engine.heartbeat(other, run.id, lease(work)),
        engine.report(other, work.step.id, lease(work), Outcome.FAILED),
        engine.decide(other, work.step.id, approve=True, by="x", note=None),
    ):
        with pytest.raises(NotFoundError):
            await attempt


async def test_heartbeat_stops_after_the_lease_is_lost(
    engine: Engine, team: uuid.UUID, db: AsyncEngine
) -> None:
    agent = await register(engine, team)
    run = await engine.create_run(team, agent="refunds", input="x")
    work = await engine.claim(team, [agent], uuid.uuid7())
    assert work is not None and await engine.heartbeat(team, run.id, lease(work))
    assert await engine.claim(team, [agent], uuid.uuid7()) is None, "a live lease is respected"
    await expire_leases(db)
    assert await engine.claim(team, [agent], uuid.uuid7()) is not None
    assert not await engine.heartbeat(team, run.id, lease(work))


async def test_lost_replies_do_not_lose_or_repeat_work(
    engine: Engine, team: uuid.UUID, db: AsyncEngine
) -> None:
    agent = await register(engine, team, tool("refund"))
    await engine.create_run(team, agent="refunds", input="x")
    mine = uuid.uuid7()
    first, again = [await engine.claim(team, [agent], mine) for _ in range(2)]
    assert first is not None and again is not None
    assert first.step.id == again.step.id and again.step.attempt == 1
    await expire_leases(db)
    assert await engine.claim(team, [agent], mine) is not None
    assert await engine.claim(team, [agent], uuid.uuid7()) is None, "asking again renews the lease"

    call = {"type": "tool_use", "id": "t1", "name": "refund", "input": {}}
    output = {"stop_reason": "tool_use", "content": [call]}
    args = (team, first.step.id, mine, Outcome.SUCCEEDED)
    a, b = [await engine.report(*args, output=output, input_tokens=5) for _ in range(2)]
    assert a is not None and b is not None and a.step.id == b.step.id
    assert (a.step.name, b.step.attempt) == ("refund", 1)
    steps = (await engine.get_run(team, a.run.id))[1]
    assert steps[0].input_tokens == 5, "usage is counted once"


async def test_a_worker_can_hand_a_run_back(engine: Engine, team: uuid.UUID) -> None:
    agent = await register(engine, team, tool("refund"))
    await engine.create_run(team, agent="refunds", input="x")
    work = await engine.claim(team, [agent], uuid.uuid7())
    assert work is not None
    call = {"type": "tool_use", "id": "t1", "name": "refund", "input": {}}
    output = {"stop_reason": "tool_use", "content": [call]}
    args = (team, work.step.id, lease(work), Outcome.SUCCEEDED)
    assert await engine.report(*args, output=output, more=False) is None
    following = await engine.claim(team, [agent], uuid.uuid7())
    assert following is not None and following.step.name == "refund"


async def test_inbox_lists_approvals_and_doubts(
    engine: Engine, team: uuid.UUID, db: AsyncEngine
) -> None:
    agent = await register(engine, team, tool("refund", needs_approval=True))
    await engine.create_run(team, agent="refunds", input="x")
    work = await engine.claim(team, [agent], uuid.uuid7())
    assert work is not None
    call = {"type": "tool_use", "id": "t1", "name": "refund", "input": {"amount": 5}}
    output = {"stop_reason": "tool_use", "content": [call]}
    args = (team, work.step.id, lease(work), Outcome.SUCCEEDED)
    assert await engine.report(*args, output=output, input_tokens=9) is None

    [(step, _)] = await engine.inbox(team)
    assert step.status == StepStatus.AWAITING_APPROVAL and step.input == {"amount": 5}
    await engine.decide(team, step.id, approve=True, by="sam", note=None)
    assert await engine.inbox(team) == []
    assert await engine.claim(team, [agent], uuid.uuid7()) is not None
    await expire_leases(db)
    assert await engine.claim(team, [agent], uuid.uuid7()) is None
    [(step, _)] = await engine.inbox(team)
    assert step.status == StepStatus.UNKNOWN


@pytest.mark.parametrize("seed", range(4))
async def test_random_crashes_never_repeat_a_risky_action(
    engine: Engine,
    team: uuid.UUID,
    db: AsyncEngine,
    seed: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Workers vanish at random moments while a person sorts out the doubts.

    ``world`` counts what really happened outside. The person looks there before
    answering, as a support agent would check the payment provider.
    """
    # By chance, one model call can meet more crashes than are allowed in real life.
    monkeypatch.setattr("stepwell.engine.rules.MAX_ATTEMPTS", 100)
    rng = random.Random(seed)  # noqa: S311
    agent = await register(engine, team, tool("refund"), tool("look", retry_safe=True))
    for i in range(6):
        await engine.create_run(team, agent="refunds", input=str(i))
    world: Counter[uuid.UUID] = Counter()
    crashes = 0

    async def worker() -> None:
        nonlocal crashes
        work = await engine.claim(team, [agent], uuid.uuid7())
        while work is not None:
            if rng.random() < 0.15:
                crashes += 1
                return  # before acting
            if work.messages is not None:
                turns = sum(m["role"] == "assistant" for m in work.messages)
                names = ["look", "refund"] if turns < 3 else []
                content = [
                    {"type": "tool_use", "id": uuid.uuid4().hex, "name": n, "input": {}}
                    for n in names
                ]
                reason = "tool_use" if names else "end_turn"
                output: dict[str, Any] = {"stop_reason": reason, "content": content}
            else:
                world[work.step.id] += 1
                output = {"content": "ok"}
            if rng.random() < 0.15:
                crashes += 1
                return  # after acting, before reporting
            work = await engine.report(
                team, work.step.id, lease(work), Outcome.SUCCEEDED, output=output
            )

    for _ in range(300):
        await asyncio.gather(*(worker() for _ in range(3)))
        for step, _run in await engine.inbox(team):
            happened = world[step.id] > 0
            answer = Resolution.HAPPENED if happened else Resolution.RETRY
            await engine.resolve(team, step.id, answer, by="sam", note=None, content=None)
        runs = await engine.list_runs(team, limit=50)
        if all(r.status == RunStatus.COMPLETED for r in runs):
            break
        await expire_leases(db)
    assert [(r.status, r.error) for r in runs] == [(RunStatus.COMPLETED, None)] * 6
    assert crashes > 5, "the test must actually crash workers"

    steps: list[Step] = []
    for run in runs:
        steps += (await engine.get_run(team, run.id))[1]
    refunds = [s for s in steps if s.name == "refund"]
    assert len(refunds) == 18
    assert all(world[s.id] == 1 for s in refunds)


async def test_migrations_match_the_models(db: AsyncEngine) -> None:
    from alembic import command

    async with db.begin() as c:
        await c.run_sync(lambda s: command.check(database.alembic_config(s)))
        await c.run_sync(lambda s: command.downgrade(database.alembic_config(s), "base"))
        await c.run_sync(lambda s: command.upgrade(database.alembic_config(s), "head"))
