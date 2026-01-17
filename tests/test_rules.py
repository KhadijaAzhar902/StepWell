"""Every way a run can move forward, stop, crash or be corrected."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

from stepwell.engine import rules
from stepwell.engine.models import Agent, Run, RunStatus, Step
from stepwell.engine.rules import Outcome

NOW = datetime(2030, 1, 1, tzinfo=UTC)


def tool(name: str, *, needs_approval: bool = False, retry_safe: bool = False) -> dict[str, Any]:
    return {"name": name, "needs_approval": needs_approval, "retry_safe": retry_safe}


class Scenario:
    """Plays the worker and the person for one run."""

    def __init__(self, *tools: dict[str, Any], max_turns: int = 10) -> None:
        self.agent = Agent(name="a", model="m", tools=list(tools), max_turns=max_turns)
        self.run = Run(id=uuid.uuid7(), input="hi", status=RunStatus.QUEUED, available_at=NOW)
        self.steps: list[Step] = []

    def claim(self) -> Step | None:
        """A new worker takes the run, whatever happened to the last one."""
        rules.recover(self.steps, self.agent, NOW)
        self.run.status, self.run.lease_id = RunStatus.RUNNING, uuid.uuid7()
        return self.advance()

    def advance(self) -> Step | None:
        return rules.advance(self.run, self.steps, self.agent, NOW)

    def report(self, step: Step, outcome: Outcome = Outcome.SUCCEEDED, **kw: Any) -> bool:
        assert step.lease_id is not None
        return rules.report(self.run, step, self.agent, step.lease_id, outcome, NOW, **kw)

    def calls(self, *names: str) -> Step | None:
        """The model asks for these tools; returns what happens next."""
        step = self.claim()
        assert step is not None and step.kind == "model"
        blocks = [
            {"type": "tool_use", "id": f"{n}-{i}", "name": n, "input": {}}
            for i, n in enumerate(names)
        ]
        assert self.report(step, output={"stop_reason": "tool_use", "content": blocks})
        return self.advance()


def test_answers_without_tools() -> None:
    s = Scenario()
    step = s.claim()
    assert step is not None
    text = {"stop_reason": "end_turn", "content": [{"type": "text", "text": "done"}]}
    s.report(step, output=text)
    assert s.advance() is None
    assert (s.run.status, s.run.output) == (RunStatus.COMPLETED, "done")


@pytest.mark.parametrize("reason", ["refusal", "max_tokens", "something_new"])
def test_other_stop_reasons_fail_the_run(reason: str) -> None:
    s = Scenario()
    step = s.claim()
    assert step is not None
    s.report(step, output={"stop_reason": reason, "content": []})
    assert s.advance() is None and s.run.status == RunStatus.FAILED


def test_turn_limit() -> None:
    s = Scenario(tool("look"), max_turns=1)
    step = s.calls("look")
    assert step is not None
    s.report(step, output={"content": "x"})
    assert s.advance() is None and s.run.status == RunStatus.FAILED


def test_invented_tool_is_reported_to_the_model() -> None:
    s = Scenario()
    following = s.calls("made_up")
    assert following is not None and following.kind == "model"
