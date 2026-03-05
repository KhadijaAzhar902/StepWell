"""The HTTP API: access control, validation and the full path of one run."""

import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from stepwell import database, keys
from stepwell.api.app import create_app
from stepwell.engine.models import KeyScope


class Api:
    def __init__(self, http: httpx.AsyncClient, worker: str, manage: str) -> None:
        self.http, self.keys = http, {"worker": worker, "manage": manage}

    async def __call__(self, who: str, method: str, path: str, **body: object) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.keys[who]}"}
        return await self.http.request(method, path, headers=headers, json=body or None)


@pytest.fixture
async def api(db: AsyncEngine, team: uuid.UUID) -> AsyncIterator[Api]:
    s = database.sessions(db)
    worker, manage = [await keys.create_key(s, team, "k", scope) for scope in KeyScope]
    transport = httpx.ASGITransport(create_app(db))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield Api(http, worker, manage)


async def test_health(api: Api) -> None:
    for path in ("/healthz", "/readyz"):
        assert (await api.http.get(path)).status_code == 204
