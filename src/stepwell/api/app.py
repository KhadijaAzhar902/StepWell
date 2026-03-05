"""Routes and access control."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from ..engine.rules import ConflictError
from ..engine.service import NotFoundError


def create_app(db: AsyncEngine) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await db.dispose()

    app = FastAPI(title="Stepwell", lifespan=lifespan)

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

    # Carrying out steps

    return app
