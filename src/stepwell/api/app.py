"""Routes and access control."""

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from .. import database
from ..accounts import keys
from ..engine.models import ApiKey, KeyScope, Run, Step
from ..engine.service import LEASE, Engine
from ..errors import ConflictError, NotFoundError
from . import schemas as s

_bearer = HTTPBearer(auto_error=False)


def create_app(db: AsyncEngine, lease: timedelta = LEASE) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await db.dispose()

    app = FastAPI(title="Stepwell", lifespan=lifespan)
    sessions = database.sessions(db)
    engine = Engine(sessions, lease)

    def allow(scope: KeyScope) -> Callable[..., Awaitable[ApiKey]]:
        async def check(
            sent: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
        ) -> ApiKey:
            key = await keys.find_key(sessions, sent.credentials) if sent else None
            if key is None:
                headers = {"WWW-Authenticate": "Bearer"}
                raise HTTPException(401, "A valid API key is required.", headers)
            if key.scope != scope:
                raise HTTPException(403, f"This needs a key with the {scope} scope.")
            return key

        return check

    Worker = Annotated[ApiKey, Depends(allow(KeyScope.WORKER))]  # noqa: N806
    Manager = Annotated[ApiKey, Depends(allow(KeyScope.MANAGE))]  # noqa: N806

    @app.exception_handler(NotFoundError)
    async def not_found(_: Request, __: Exception) -> Response:
        return JSONResponse({"detail": "Not found."}, 404)

    @app.exception_handler(ConflictError)
    async def conflict(_: Request, error: Exception) -> Response:
        return JSONResponse({"detail": str(error)}, 409)

    @app.get("/healthz", status_code=204)
    async def health() -> None:
        """The process is up."""

    @app.get("/readyz", status_code=204)
    async def ready() -> None:
        """The database answers."""
        async with db.connect() as c:
            await c.execute(text("SELECT 1"))

    # Managing runs

    @app.post("/v1/runs", status_code=201, response_model=s.RunOut)
    async def create_run(body: s.RunIn, key: Manager) -> Run:
        return await engine.create_run(key.team_id, **body.model_dump())

    @app.get("/v1/runs", response_model=list[s.RunOut])
    async def list_runs(
        key: Manager,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        before: uuid.UUID | None = None,
    ) -> list[Run]:
        return await engine.list_runs(key.team_id, limit=limit, before=before)

    @app.get("/v1/runs/{run_id}")
    async def get_run(run_id: uuid.UUID, key: Manager) -> s.RunDetail:
        return s.RunDetail.of(*await engine.get_run(key.team_id, run_id))

    @app.post("/v1/runs/{run_id}/cancel", response_model=s.RunOut)
    async def cancel_run(run_id: uuid.UUID, key: Manager) -> Run:
        return await engine.cancel(key.team_id, run_id, by=key.name)

    @app.get("/v1/inbox")
    async def inbox(key: Manager) -> list[s.InboxItem]:
        return [
            s.InboxItem(step=s.StepOut.model_validate(step), run=s.RunOut.model_validate(run))
            for step, run in await engine.inbox(key.team_id)
        ]

    @app.post("/v1/steps/{step_id}/decision", response_model=s.StepOut)
    async def decide(step_id: uuid.UUID, body: s.DecisionIn, key: Manager) -> Step:
        return await engine.decide(key.team_id, step_id, by=key.name, **body.model_dump())

    @app.post("/v1/steps/{step_id}/resolution", response_model=s.StepOut)
    async def resolve(step_id: uuid.UUID, body: s.ResolutionIn, key: Manager) -> Step:
        return await engine.resolve(key.team_id, step_id, by=key.name, **body.model_dump())

    # Carrying out steps

    @app.put("/v1/agents/{name}")
    async def register_agent(
        name: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")], body: s.AgentIn, key: Worker
    ) -> s.RegisteredOut:
        agent = await engine.register_agent(key.team_id, name=name, **body.model_dump())
        fields = s.AgentOut.model_validate(agent).model_dump()
        return s.RegisteredOut(**fields, serves=await engine.served_by(agent))

    @app.post("/v1/worker/claim")
    async def claim(body: s.ClaimIn, key: Worker) -> s.WorkOut | None:
        return s.WorkOut.of(
            await engine.claim(key.team_id, body.agent_ids, body.lease_id), engine.lease
        )

    @app.post("/v1/worker/steps/{step_id}/report")
    async def report(step_id: uuid.UUID, body: s.ReportIn, key: Worker) -> s.WorkOut | None:
        values: dict[str, Any] = body.model_dump()
        return s.WorkOut.of(await engine.report(key.team_id, step_id, **values), engine.lease)

    @app.post("/v1/worker/runs/{run_id}/heartbeat")
    async def heartbeat(run_id: uuid.UUID, body: s.LeaseIn, key: Worker) -> s.LeaseOut:
        return s.LeaseOut(held=await engine.heartbeat(key.team_id, run_id, body.lease_id))

    return app
