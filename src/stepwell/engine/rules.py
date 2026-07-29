"""What a run does next.

These functions change Run and Step objects in memory and never touch the
database or the clock, so every crash and approval path can be tested directly.

The central rule: a tool that is not safe to repeat is never started twice
unless a person has said that the first attempt did not take effect.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from ..errors import ConflictError
from .models import FINAL, SETTLED, Agent, Run, RunStatus, Step, StepKind, StepStatus

MAX_ATTEMPTS = 5
_BACKOFF = [timedelta(seconds=s) for s in (2, 10, 30, 120)]


_ENDED = ("end_turn", "stop_sequence")
_CONTINUES = ("tool_use", "pause_turn")


class Outcome(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"  # it definitely did not take effect
    UNCERTAIN = "uncertain"  # an error left the result in doubt


class Resolution(StrEnum):
    HAPPENED = "happened"
    RETRY = "retry"
    GIVE_UP = "give_up"


def advance(
    run: Run, steps: list[Step], agent: Agent, now: datetime, *, pause: bool = False
) -> Step | None:
    """Start and return the next step, or return None if the run must stop.

    New steps are appended to ``steps``. When None is returned the run has
    finished, is waiting for a person or, if ``pause`` was set, is back in the
    queue with nothing started.
    """
    step = _next(run, steps, agent, now)
    if step is None:
        return None
    if pause:
        run.status, run.lease_id, run.available_at = RunStatus.QUEUED, None, now
        return None
    return _start(run, step, now)


def recover(steps: Sequence[Step], agent: Agent, now: datetime) -> None:
    """Deal with steps that a vanished worker had started but not finished."""
    for step in steps:
        if step.status == StepStatus.STARTED:
            _in_doubt(step, agent, now, "the worker stopped before reporting a result")


def report(
    run: Run,
    step: Step,
    agent: Agent,
    lease_id: uuid.UUID,
    outcome: Outcome,
    now: datetime,
    *,
    output: dict[str, Any] | None = None,
    error: str | None = None,
) -> bool:
    """Record what a worker says about a step. True if it may carry on.

    A worker that lost its lease may still settle a step it started, as long as
    nobody has started that step again: its word is better than a guess.
    """
    late = step.status == StepStatus.UNKNOWN
    if step.lease_id != lease_id or not (late or step.status == StepStatus.STARTED):
        raise ConflictError("this step is no longer yours to report on")
    if outcome == Outcome.UNCERTAIN:
        if late:
            return False
        _in_doubt(step, agent, now, error or "the result is uncertain")
        if step.status == StepStatus.READY and run.status not in FINAL:
            run.status = RunStatus.QUEUED
            run.lease_id = None
            run.available_at = now + _BACKOFF[min(step.attempt, len(_BACKOFF)) - 1]
            return False
    else:
        step.status = StepStatus.SUCCEEDED if outcome == Outcome.SUCCEEDED else StepStatus.FAILED
        step.output, step.error, step.settled_at = output, error, now
    if run.status in FINAL:
        return False
    if late:
        _wake(run, now)
        return False
    return run.lease_id == lease_id


def decide(
    run: Run, step: Step, *, approve: bool, by: str, note: str | None, now: datetime
) -> None:
    """Record a person's approval or rejection."""
    _require_open(run)
    if step.status != StepStatus.AWAITING_APPROVAL:
        raise ConflictError("this action is not waiting for approval")
    step.decided_by, step.decision_note = by, note
    if approve:
        step.status = StepStatus.READY
    else:
        step.status, step.settled_at = StepStatus.REJECTED, now
    _wake(run, now)


def resolve(
    run: Run,
    step: Step,
    resolution: Resolution,
    *,
    by: str,
    note: str | None,
    content: str | None,
    now: datetime,
) -> None:
    """Record what a person found out about an action that was in doubt."""
    _require_open(run)
    if step.status != StepStatus.UNKNOWN:
        raise ConflictError("this action is not in doubt")
    step.decided_by, step.decision_note = by, note
    match resolution:
        case Resolution.HAPPENED:
            step.status, step.settled_at = StepStatus.SUCCEEDED, now
            step.output = {"content": content or "The action was confirmed to have completed."}
        case Resolution.RETRY:
            step.status, step.attempt = StepStatus.READY, 0
        case Resolution.GIVE_UP:
            step.status, step.settled_at = StepStatus.FAILED, now
            step.error = content or "A person reviewed this action and stopped it."
    _wake(run, now)


def cancel(run: Run, now: datetime) -> None:
    """Stop a run. An action already in progress may still finish and report."""
    _require_open(run)
    _finish(run, RunStatus.CANCELLED, now)


def retry(run: Run, steps: Sequence[Step], now: datetime) -> None:
    """Ask the model again after its call failed or stopped early."""
    last = next((s for s in reversed(steps) if s.kind == StepKind.MODEL), None)
    if run.status != RunStatus.FAILED or last is None or not _broke_off(last):
        raise ConflictError("only a run whose last model call failed can be retried")
    last.status, last.attempt, last.settled_at = StepStatus.READY, 0, None
    last.output = last.error = None
    run.status, run.available_at = RunStatus.QUEUED, now
    run.error = run.finished_at = None


def _broke_off(step: Step) -> bool:
    if step.status == StepStatus.FAILED:
        return True
    return step.output is not None and step.output.get("stop_reason") not in _ENDED + _CONTINUES


def conversation(run: Run, steps: Sequence[Step]) -> list[dict[str, Any]]:
    """The model's messages so far.

    Assistant content is replayed exactly as received: the API rejects history
    whose thinking blocks have been altered.
    """
    messages: list[dict[str, Any]] = [{"role": "user", "content": run.input}]
    results: dict[str, Step] = {s.tool_use_id: s for s in steps if s.tool_use_id}
    for step in steps:
        if step.kind != StepKind.MODEL or step.status != StepStatus.SUCCEEDED:
            continue
        content = (step.output or {}).get("content", [])
        messages.append({"role": "assistant", "content": content})
        calls = [b["id"] for b in content if b.get("type") == "tool_use"]
        if calls and all(i in results and results[i].status in SETTLED for i in calls):
            messages.append({"role": "user", "content": [_tool_result(results[i]) for i in calls]})
    return messages


def _next(run: Run, steps: list[Step], agent: Agent, now: datetime) -> Step | None:
    """Find the next step, or finish the run or leave it waiting for a person."""
    last = next((s for s in reversed(steps) if s.kind == StepKind.MODEL), None)
    if last is None:
        return _add_model_step(run, steps, agent, now)
    if last.status == StepStatus.READY:
        return last
    if last.status != StepStatus.SUCCEEDED or last.output is None:
        _finish(run, RunStatus.FAILED, now, error=last.error or "the model call failed")
        return None

    reason = last.output.get("stop_reason")
    content = last.output.get("content", [])
    if reason in _ENDED:
        text = "".join(b.get("text", "") for b in content if b.get("type") == "text")
        _finish(run, RunStatus.COMPLETED, now, output=text)
        return None
    if reason not in _CONTINUES:
        _finish(run, RunStatus.FAILED, now, error=f"the model stopped early: {reason}")
        return None

    calls = [b for b in content if b.get("type") == "tool_use"] if reason == "tool_use" else []
    turn = [_tool_step(run, steps, agent, call, now) for call in calls]
    # With one action in doubt, taking further actions could make things worse.
    if not any(s.status == StepStatus.UNKNOWN for s in turn):
        ready = next((s for s in turn if s.status == StepStatus.READY), None)
        if ready is not None:
            return ready
    if any(s.status not in SETTLED for s in turn):
        run.status = RunStatus.WAITING
        run.lease_id = None
        return None

    if sum(s.kind == StepKind.MODEL for s in steps) >= agent.max_turns:
        _finish(run, RunStatus.FAILED, now, error=f"stopped after {agent.max_turns} turns")
        return None
    return _add_model_step(run, steps, agent, now)


def _tool_result(step: Step) -> dict[str, Any]:
    if step.status == StepStatus.SUCCEEDED:
        text, is_error = (step.output or {}).get("content", ""), False
    elif step.status == StepStatus.REJECTED:
        reason = f" Reason: {step.decision_note}" if step.decision_note else ""
        text, is_error = f"A person declined this action. Do not try it again.{reason}", True
    else:
        text, is_error = step.error or "The tool failed.", True
    return {
        "type": "tool_result",
        "tool_use_id": step.tool_use_id,
        "content": text,
        "is_error": is_error,
    }


def _tool_step(
    run: Run, steps: list[Step], agent: Agent, call: dict[str, Any], now: datetime
) -> Step:
    found = next((s for s in steps if s.tool_use_id == call["id"]), None)
    if found is not None:
        return found
    step = _new_step(run, steps, StepKind.TOOL, call["name"], now)
    step.tool_use_id, step.input = call["id"], call.get("input", {})
    tool = _tool(agent, step.name)
    if tool is None:
        step.status, step.settled_at = StepStatus.FAILED, now
        step.error = f"There is no tool named {step.name}."
    elif tool["needs_approval"]:
        step.status = StepStatus.AWAITING_APPROVAL
    return step


def _tool(agent: Agent, name: str) -> dict[str, Any] | None:
    return next((t for t in agent.tools if t["name"] == name), None)


def _in_doubt(step: Step, agent: Agent, now: datetime, error: str) -> None:
    step.error = error
    if step.kind == StepKind.MODEL:
        # Asking the model again costs money but changes nothing in the world.
        repeatable = True
    else:
        tool = _tool(agent, step.name)
        repeatable = tool is not None and bool(tool["retry_safe"])
    if repeatable and step.attempt < MAX_ATTEMPTS:
        step.status = StepStatus.READY
    elif step.kind == StepKind.MODEL:
        step.status, step.settled_at = StepStatus.FAILED, now
    else:
        step.status = StepStatus.UNKNOWN


def _add_model_step(run: Run, steps: list[Step], agent: Agent, now: datetime) -> Step:
    return _new_step(run, steps, StepKind.MODEL, agent.model, now)


def _new_step(run: Run, steps: list[Step], kind: StepKind, name: str, now: datetime) -> Step:
    step = Step(
        id=uuid.uuid7(),
        run_id=run.id,
        seq=len(steps) + 1,
        kind=kind,
        status=StepStatus.READY,
        name=name,
        attempt=0,
        input_tokens=0,
        output_tokens=0,
        created_at=now,
    )
    steps.append(step)
    return step


def _start(run: Run, step: Step, now: datetime) -> Step:
    step.status, step.started_at, step.lease_id = StepStatus.STARTED, now, run.lease_id
    step.attempt += 1
    return step


def _finish(
    run: Run,
    status: RunStatus,
    now: datetime,
    *,
    output: str | None = None,
    error: str | None = None,
) -> None:
    run.status, run.output, run.error = status, output, error
    run.finished_at, run.lease_id = now, None


def _wake(run: Run, now: datetime) -> None:
    if run.status == RunStatus.WAITING:
        run.status, run.available_at = RunStatus.QUEUED, now


def _require_open(run: Run) -> None:
    if run.status in FINAL:
        raise ConflictError(f"this run is already {run.status}")
