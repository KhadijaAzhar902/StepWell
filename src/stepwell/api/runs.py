"""Starting, watching, approving and cancelling runs."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from ..engine.models import Agent, Run, RunStatus, Step
from . import schemas as s
from .access import Approver, EngineDep, Viewer

router = APIRouter(prefix="/v1", tags=["runs"])


@router.post("/runs", status_code=201, response_model=s.RunOut)
async def create_run(body: s.RunIn, caller: Approver, engine: EngineDep) -> Run:
    return await engine.create_run(caller.team_id, **body.model_dump())


@router.get("/runs", response_model=list[s.RunOut])
async def list_runs(
    caller: Viewer,
    engine: EngineDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before: uuid.UUID | None = None,
    status: RunStatus | None = None,
    agent: str | None = None,
) -> list[Run]:
    return await engine.list_runs(
        caller.team_id, limit=limit, before=before, status=status, agent=agent
    )


@router.get("/runs/{run_id}")
async def get_run(run_id: uuid.UUID, caller: Viewer, engine: EngineDep) -> s.RunDetail:
    return s.RunDetail.of(*await engine.get_run(caller.team_id, run_id))


@router.post("/runs/{run_id}/cancel", response_model=s.RunOut)
async def cancel_run(run_id: uuid.UUID, caller: Approver, engine: EngineDep) -> Run:
    return await engine.cancel(caller.team_id, run_id, by=caller.name)


@router.post("/runs/{run_id}/retry", response_model=s.RunOut)
async def retry_run(run_id: uuid.UUID, caller: Approver, engine: EngineDep) -> Run:
    return await engine.retry(caller.team_id, run_id, by=caller.name)


@router.get("/agents", response_model=list[s.AgentOut])
async def list_agents(caller: Viewer, engine: EngineDep) -> list[Agent]:
    return await engine.list_agents(caller.team_id)


@router.get("/inbox")
async def inbox(caller: Viewer, engine: EngineDep) -> list[s.InboxItem]:
    """Actions that need a person, longest waiting first."""
    return [
        s.InboxItem(step=s.StepOut.model_validate(step), run=s.RunOut.model_validate(run))
        for step, run in await engine.inbox(caller.team_id)
    ]


@router.post("/steps/{step_id}/decision", response_model=s.StepOut)
async def decide(
    step_id: uuid.UUID, body: s.DecisionIn, caller: Approver, engine: EngineDep
) -> Step:
    return await engine.decide(caller.team_id, step_id, by=caller.name, **body.model_dump())


@router.post("/steps/{step_id}/resolution", response_model=s.StepOut)
async def resolve(
    step_id: uuid.UUID, body: s.ResolutionIn, caller: Approver, engine: EngineDep
) -> Step:
    return await engine.resolve(caller.team_id, step_id, by=caller.name, **body.model_dump())
