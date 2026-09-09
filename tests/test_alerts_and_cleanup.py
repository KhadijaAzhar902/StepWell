"""Slack alerts and deleting old data."""

import json
import uuid
from datetime import timedelta

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from stepwell import alerts, database
from stepwell.accounts import settings
from stepwell.alerts import Alert
from stepwell.cleanup import clean_up
from stepwell.engine.models import Run, Step
from stepwell.engine.rules import Outcome
from stepwell.engine.service import Engine

HOOK = "https://hooks.slack.com/services/T/B/secret"
REFUND = {"name": "refund", "needs_approval": True, "retry_safe": False}
CALLS = [
    {"type": "tool_use", "id": i, "name": "refund", "input": {"card": "4242"}} for i in ("a", "b")
]


async def waiting_run(engine: Engine, team: uuid.UUID) -> Run:
    agent = await engine.register_agent(
        team, name="helper", model="m", instructions="", tools=[REFUND], max_turns=9
    )
    run = await engine.create_run(team, agent="helper", input="x")
    lease = uuid.uuid7()
    work = await engine.claim(team, [agent.id], lease)
    assert work is not None
    output = {"stop_reason": "tool_use", "content": CALLS}
    await engine.report(team, work.step.id, lease, Outcome.SUCCEEDED, output=output)
    return run


async def test_each_action_is_announced_once(
    engine: Engine, team: uuid.UUID, db: AsyncEngine
) -> None:
    sessions = database.sessions(db)
    await settings.change(sessions, team, {"slack_webhook": HOOK}, by="sam")
    run = await waiting_run(engine, team)
    sent: list[str] = []
    slack_is_up = False

    def slack(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == HOOK
        if not slack_is_up:
            return httpx.Response(503)
        sent.append(json.loads(request.content)["text"])
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(slack)) as http:

        async def send() -> int:
            return await alerts.send_due(sessions, http, "https://stepwell.test")

        assert await send() == 2
        assert (sent, await send()) == ([], 0), "a failed alert waits before the next try"
        slack_is_up = True
        async with sessions.begin() as s:
            await s.execute(update(Alert).values(next_try_at=func.now()))
        assert (await send(), await send()) == (2, 0)
        assert len(sent) == 2
        assert all(
            "refund" in m and f"https://stepwell.test/{team}/runs/{run.id}" in m for m in sent
        )
        assert not any("4242" in m for m in sent), "customer data must not go to Slack"


async def test_decided_actions_are_not_announced(
    engine: Engine, team: uuid.UUID, db: AsyncEngine
) -> None:
    sessions = database.sessions(db)
    await settings.change(sessions, team, {"slack_webhook": HOOK}, by="sam")
    run = await waiting_run(engine, team)
    await engine.cancel(team, run.id, by="sam")

    def slack(_: httpx.Request) -> httpx.Response:
        raise AssertionError("must not be called")

    async with httpx.AsyncClient(transport=httpx.MockTransport(slack)) as http:
        assert await alerts.send_due(sessions, http, "https://stepwell.test") == 2


async def test_old_runs_are_deleted_only_when_the_team_asks(
    engine: Engine, team: uuid.UUID, db: AsyncEngine
) -> None:
    sessions = database.sessions(db)
    old, recent = [await waiting_run(engine, team) for _ in range(2)]
    still_open = await waiting_run(engine, team)
    for run, days in ((old, 31), (recent, 29)):
        await engine.cancel(team, run.id, by="sam")
        async with sessions.begin() as s:
            finished = func.now() - timedelta(days=days)
            await s.execute(update(Run).where(Run.id == run.id).values(finished_at=finished))
    assert await clean_up(sessions) == 0
    await settings.change(sessions, team, {"retention_days": 30}, by="sam")
    assert await clean_up(sessions) == 1
    assert {r.id for r in await engine.list_runs(team, limit=9)} == {recent.id, still_open.id}
    async with sessions() as s:
        assert await s.scalar(select(func.count()).where(Step.run_id == old.id)) == 0
