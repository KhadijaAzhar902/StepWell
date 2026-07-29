"""Every way a run can move forward, stop, crash or be corrected."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

from stepwell.engine import rules
from stepwell.engine.models import Agent, Run, RunStatus, Step, StepStatus
from stepwell.engine.rules import Outcome, Resolution
from stepwell.errors import ConflictError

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


def test_tool_result_goes_back_to_the_model() -> None:
    s = Scenario(tool("look"))
    step = s.calls("look")
    assert step is not None
    s.report(step, output={"content": "42"})
    after = s.advance()
    assert after is not None and after.kind == "model"
    result = rules.conversation(s.run, s.steps)[-1]["content"][0]
    assert (result["content"], result["is_error"]) == ("42", False)


def test_crash_during_a_risky_action_stops_for_a_person() -> None:
    s = Scenario(tool("refund"))
    step = s.calls("refund")
    assert step is not None
    assert s.claim() is None
    assert (step.status, s.run.status) == (StepStatus.UNKNOWN, RunStatus.WAITING)
    assert s.claim() is None, "claiming again must not start it either"


def test_nothing_else_runs_while_an_action_is_in_doubt() -> None:
    s = Scenario(tool("refund"), tool("email"))
    assert s.calls("refund", "email") is not None
    assert s.claim() is None
    assert [x.status for x in s.steps[1:]] == [StepStatus.UNKNOWN, StepStatus.READY]


def test_crash_during_a_retry_safe_tool_repeats_it_with_the_same_key() -> None:
    s = Scenario(tool("look", retry_safe=True))
    first = s.calls("look")
    assert first is not None
    key = first.id
    again = s.claim()
    assert again is first and again.id == key and again.attempt == 2


def test_a_tool_that_keeps_killing_workers_is_given_to_a_person() -> None:
    s = Scenario(tool("look", retry_safe=True))
    step = s.calls("look")
    for _ in range(rules.MAX_ATTEMPTS):
        step = s.claim()
    assert step is None and s.steps[-1].status == StepStatus.UNKNOWN


def test_late_result_settles_the_doubt() -> None:
    s = Scenario(tool("refund"))
    step = s.calls("refund")
    assert step is not None
    s.claim()
    assert not s.report(step, output={"content": "refunded"})
    assert (step.status, s.run.status) == (StepStatus.SUCCEEDED, RunStatus.QUEUED)


def test_result_from_a_replaced_attempt_is_refused() -> None:
    s = Scenario(tool("look", retry_safe=True))
    step = s.calls("look")
    assert step is not None and step.lease_id is not None
    old = step.lease_id
    s.claim()
    with pytest.raises(ConflictError):
        rules.report(s.run, step, s.agent, old, Outcome.SUCCEEDED, NOW, output={"content": "x"})


@pytest.mark.parametrize(
    ("resolution", "status"),
    [
        (Resolution.HAPPENED, StepStatus.SUCCEEDED),
        (Resolution.RETRY, StepStatus.READY),
        (Resolution.GIVE_UP, StepStatus.FAILED),
    ],
)
def test_a_person_settles_the_doubt(resolution: Resolution, status: StepStatus) -> None:
    s = Scenario(tool("refund"))
    step = s.calls("refund")
    assert step is not None
    s.claim()
    rules.resolve(s.run, step, resolution, by="sam", note=None, content=None, now=NOW)
    assert (step.status, s.run.status) == (status, RunStatus.QUEUED)
    following = s.claim()
    assert following is not None
    assert (following is step) == (resolution == Resolution.RETRY)


def test_approval_is_required_before_starting() -> None:
    s = Scenario(tool("refund", needs_approval=True))
    assert s.calls("refund") is None
    step = s.steps[-1]
    assert s.run.status == RunStatus.WAITING and step.attempt == 0
    assert s.claim() is None
    rules.decide(s.run, step, approve=True, by="sam", note=None, now=NOW)
    assert s.claim() is step
    with pytest.raises(ConflictError):
        rules.decide(s.run, step, approve=False, by="sam", note=None, now=NOW)


def test_rejection_is_explained_to_the_model() -> None:
    s = Scenario(tool("refund", needs_approval=True))
    s.calls("refund")
    rules.decide(s.run, s.steps[-1], approve=False, by="sam", note="too much", now=NOW)
    following = s.claim()
    assert following is not None and following.kind == "model"
    result = rules.conversation(s.run, s.steps)[-1]["content"][0]
    assert result["is_error"] and "too much" in result["content"]


def test_uncertain_retry_safe_tool_backs_off() -> None:
    s = Scenario(tool("look", retry_safe=True))
    step = s.calls("look")
    assert step is not None
    assert not s.report(step, Outcome.UNCERTAIN, error="timeout")
    assert s.run.status == RunStatus.QUEUED and s.run.available_at > NOW


def test_uncertain_risky_tool_stops_for_a_person() -> None:
    s = Scenario(tool("refund"))
    step = s.calls("refund")
    assert step is not None
    assert s.report(step, Outcome.UNCERTAIN, error="timeout")
    assert s.advance() is None and step.status == StepStatus.UNKNOWN


def test_model_failures_end_the_run_eventually() -> None:
    s = Scenario()
    for _ in range(rules.MAX_ATTEMPTS):
        step = s.claim()
        assert step is not None
        s.report(step, Outcome.UNCERTAIN, error="overloaded")
    assert s.claim() is None
    assert (s.run.status, s.run.error) == (RunStatus.FAILED, "overloaded")


def test_a_failed_model_call_can_be_retried() -> None:
    s = Scenario(tool("look", retry_safe=True))
    look = s.calls("look")
    assert look is not None
    s.report(look, output={"content": "x"})
    for _ in range(rules.MAX_ATTEMPTS):
        step = s.claim()
        assert step is not None
        s.report(step, Outcome.UNCERTAIN, error="overloaded")
    assert s.claim() is None and s.run.status == RunStatus.FAILED
    rules.retry(s.run, s.steps, NOW)
    assert (s.run.status, s.run.error, s.run.finished_at) == (RunStatus.QUEUED, None, None)
    step = s.claim()
    assert step is s.steps[-1] and step.attempt == 1, "it continues; the tool is not used again"
    with pytest.raises(ConflictError):
        rules.retry(s.run, s.steps, NOW)


@pytest.mark.parametrize("reason", ["refusal", "max_tokens", "something_new"])
def test_other_stop_reasons_fail_the_run(reason: str) -> None:
    s = Scenario()
    step = s.claim()
    assert step is not None
    s.report(step, output={"stop_reason": reason, "content": []})
    assert s.advance() is None and s.run.status == RunStatus.FAILED
    rules.retry(s.run, s.steps, NOW)
    assert s.claim() is step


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


def test_cancelled_run_still_records_the_action_in_progress() -> None:
    s = Scenario(tool("refund"))
    step = s.calls("refund")
    assert step is not None
    rules.cancel(s.run, NOW)
    assert not s.report(step, output={"content": "refunded"})
    assert (step.status, s.run.status) == (StepStatus.SUCCEEDED, RunStatus.CANCELLED)
