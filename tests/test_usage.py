"""Counting usage and pausing at the monthly limit."""

import uuid

from sqlalchemy.ext.asyncio import AsyncEngine

from stepwell import database, usage
from stepwell.accounts import settings
from stepwell.engine.models import StepStatus
from stepwell.engine.rules import Outcome
from stepwell.engine.service import Engine

CALL = {"type": "tool_use", "id": "t", "name": "look", "input": {}}
LOOK = {"stop_reason": "tool_use", "content": [CALL]}
TOOL = {"name": "look", "needs_approval": False, "retry_safe": True}


async def test_a_team_pauses_at_its_limit(engine: Engine, team: uuid.UUID, db: AsyncEngine) -> None:
    sessions = database.sessions(db)
    agent = await engine.register_agent(
        team, name="a", model="m", instructions="", tools=[TOOL], max_turns=9
    )
    run = await engine.create_run(team, agent="a", input="x", request_key="k")
    await engine.create_run(team, agent="a", input="x", request_key="k")
    await settings.change(sessions, team, {"monthly_token_limit": 150}, by="sam")

    lease = uuid.uuid7()
    work = await engine.claim(team, [agent.id], lease)
    assert work is not None
    for _ in range(2):  # the second report repeats the first
        following = await engine.report(
            team,
            work.step.id,
            lease,
            Outcome.SUCCEEDED,
            output=LOOK,
            input_tokens=100,
            output_tokens=50,
        )
        assert following is None, "the limit is reached, so nothing more may start"
    month = await usage.this_month(sessions, team)
    assert (month.tokens, month.paused) == (150, True)
    [day] = month.days
    assert (day.runs, day.model_calls, day.tool_calls) == (1, 1, 0)
    assert await engine.claim(team, [agent.id], uuid.uuid7()) is None

    await settings.change(sessions, team, {"monthly_token_limit": None}, by="sam")
    work = await engine.claim(team, [agent.id], uuid.uuid7())
    assert work is not None and work.step.name == "look", "the run continues where it paused"
    steps = (await engine.get_run(team, run.id))[1]
    assert [s.status for s in steps] == [StepStatus.SUCCEEDED, StepStatus.STARTED]


async def test_a_final_answer_is_delivered_even_at_the_limit(
    engine: Engine, team: uuid.UUID, db: AsyncEngine
) -> None:
    agent = await engine.register_agent(
        team, name="a", model="m", instructions="", tools=[], max_turns=9
    )
    run = await engine.create_run(team, agent="a", input="x")
    lease = uuid.uuid7()
    work = await engine.claim(team, [agent.id], lease)
    assert work is not None
    await settings.change(database.sessions(db), team, {"monthly_token_limit": 1}, by="sam")
    answer = {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Hi"}]}
    done = Outcome.SUCCEEDED
    await engine.report(team, work.step.id, lease, done, output=answer, output_tokens=5)
    run, _ = await engine.get_run(team, run.id)
    assert (run.status, run.output) == ("completed", "Hi")
