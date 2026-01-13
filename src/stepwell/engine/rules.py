"""What a run does next.

These functions change Run and Step objects in memory and never touch the
database or the clock, so every crash and approval path can be tested directly.

The central rule: a tool that is not safe to repeat is never started twice
unless a person has said that the first attempt did not take effect.
"""

import uuid
from datetime import datetime
from typing import Any

from .models import Agent, Run, RunStatus, Step, StepKind, StepStatus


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
