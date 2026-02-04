"""Each database test gets its own empty schema."""

import os
import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from stepwell import database
from stepwell.engine.models import Team
from stepwell.engine.service import Engine


@pytest.fixture
async def db() -> AsyncIterator[AsyncEngine]:
    url = os.environ.get("STEPWELL_TEST_DATABASE_URL")
    if not url:
        pytest.skip("STEPWELL_TEST_DATABASE_URL is not set")
    schema = f"test_{uuid.uuid4().hex}"
    admin = create_async_engine(url)
    async with admin.begin() as c:
        await c.execute(text(f"CREATE SCHEMA {schema}"))
    engine = create_async_engine(
        url, connect_args={"server_settings": {"search_path": schema}}, pool_size=10
    )
    try:
        await database.migrate(engine)
        yield engine
    finally:
        await engine.dispose()
        async with admin.begin() as c:
            await c.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await admin.dispose()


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
