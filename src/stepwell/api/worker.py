"""What workers call. The SDK does this for you."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Path

from . import schemas as s
from .access import EngineDep, Worker

router = APIRouter(prefix="/v1", tags=["worker"])


@router.put("/agents/{name}")
async def register_agent(
    name: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    body: s.AgentIn,
    caller: Worker,
    engine: EngineDep,
) -> s.RegisteredOut:
    agent = await engine.register_agent(caller.team_id, name=name, **body.model_dump())
    fields = s.AgentOut.model_validate(agent).model_dump()
    return s.RegisteredOut(**fields, serves=await engine.served_by(agent))


@router.post("/worker/claim")
async def claim(body: s.ClaimIn, caller: Worker, engine: EngineDep) -> s.WorkOut | None:
    work = await engine.claim(caller.team_id, body.agent_ids, body.lease_id)
    return s.WorkOut.of(work, engine.lease)


@router.post("/worker/steps/{step_id}/report")
async def report(
    step_id: uuid.UUID, body: s.ReportIn, caller: Worker, engine: EngineDep
) -> s.WorkOut | None:
    work = await engine.report(caller.team_id, step_id, **body.model_dump())
    return s.WorkOut.of(work, engine.lease)


@router.post("/worker/runs/{run_id}/heartbeat")
async def heartbeat(
    run_id: uuid.UUID, body: s.LeaseIn, caller: Worker, engine: EngineDep
) -> s.LeaseOut:
    return s.LeaseOut(held=await engine.heartbeat(caller.team_id, run_id, body.lease_id))
