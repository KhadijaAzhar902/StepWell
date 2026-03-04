"""Each test process gets its own schema, emptied before every database test."""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator, Iterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from stepwell import database
from stepwell.engine.models import Base, Team
from stepwell.engine.service import Engine


def _connect(url: str, schema: str) -> AsyncEngine:
    settings = {"server_settings": {"search_path": schema}}
    return create_async_engine(url, connect_args=settings, pool_size=10)


@pytest.fixture(scope="session")
def schema() -> Iterator[tuple[str, str]]:
    url = os.environ.get("STEPWELL_TEST_DATABASE_URL")
    if not url:
        pytest.skip("STEPWELL_TEST_DATABASE_URL is not set")
    name = f"test_{uuid.uuid4().hex}"

    async def run(sql: str, *, migrate: bool = False) -> None:
        engine = _connect(url, name)
        async with engine.begin() as c:
            await c.execute(text(sql))
        if migrate:
            await database.migrate(engine)
        await engine.dispose()

    try:
        asyncio.run(run(f"CREATE SCHEMA {name}", migrate=True))
        yield url, name
    finally:
        asyncio.run(run(f"DROP SCHEMA IF EXISTS {name} CASCADE"))


@pytest.fixture
async def db(schema: tuple[str, str]) -> AsyncIterator[AsyncEngine]:
    engine = _connect(*schema)
    async with engine.begin() as c:
        tables = ", ".join(Base.metadata.tables)
        await c.execute(text(f"TRUNCATE {tables} CASCADE"))
    yield engine
    await engine.dispose()


@pytest.fixture
def engine(db: AsyncEngine) -> Engine:
    return Engine(database.sessions(db))


@pytest.fixture
async def team(db: AsyncEngine) -> uuid.UUID:
    async with database.sessions(db).begin() as s:
        row = Team(name="Acme")
        s.add(row)
        await s.flush()
        return row.id
