"""Putting the API together."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from .. import database
from ..accounts.service import Accounts
from ..background import background_jobs
from ..engine.service import LEASE, Engine
from ..errors import ConflictError, DeniedError, NotFoundError, SlowDownError
from . import accounts, runs, worker
from .middleware import Requests
from .rate_limit import RateLimit
from .web import serve_web


def create_app(
    db: AsyncEngine,
    *,
    lease: timedelta = LEASE,
    public_url: str = "https://localhost",
    web: Path | None = None,
    requests_per_second: float = 100,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with background_jobs(app.state.sessions, public_url):
            yield
        await db.dispose()

    app = FastAPI(title="Stepwell", lifespan=lifespan)
    app.add_middleware(Requests)
    app.state.sessions = database.sessions(db)
    app.state.engine = Engine(app.state.sessions, lease)
    app.state.accounts = Accounts(app.state.sessions)
    app.state.secure_cookies = public_url.startswith("https://")
    app.state.rate_limit = RateLimit(requests_per_second, burst=2 * requests_per_second)
    for router in (accounts.router, runs.router, worker.router):
        app.include_router(router)

    def answer(error: type[Exception], status: int) -> None:
        async def handler(_: Request, raised: Exception) -> Response:
            return JSONResponse({"detail": str(raised) or "Not found."}, status)

        app.add_exception_handler(error, handler)

    answer(NotFoundError, 404)
    answer(ConflictError, 409)
    answer(DeniedError, 403)
    answer(SlowDownError, 429)

    @app.get("/healthz", status_code=204)
    async def health() -> None:
        """The process is up."""

    @app.get("/readyz", status_code=204)
    async def ready() -> None:
        """The database answers."""
        async with db.connect() as c:
            await c.execute(text("SELECT 1"))

    if web is not None:
        serve_web(app, web)
    return app
