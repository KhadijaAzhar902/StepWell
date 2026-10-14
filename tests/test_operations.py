"""Logs, metrics and the size limit."""

import json
import logging
import uuid

import httpx
import pytest
from prometheus_client import generate_latest
from sqlalchemy.ext.asyncio import AsyncEngine

from stepwell import database, metrics
from stepwell.api.app import create_app
from stepwell.api.middleware import MAX_BODY
from stepwell.engine.service import Engine
from stepwell.logs import JsonFormatter


async def test_requests_are_limited_timed_and_logged(
    db: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    transport = httpx.ASGITransport(create_app(db))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        big = {"email": "a@b.co", "password": "x" * MAX_BODY}
        assert (await http.post("/v1/sign-in", json=big)).status_code == 413
        r = await http.get("/v1/runs/0198a5e2-0000-7000-8000-000000000000")
    assert r.status_code == 401
    [line] = [r for r in caplog.records if getattr(r, "status", None) == 401]
    fields = json.loads(JsonFormatter().format(line))
    assert fields["route"] == "/v1/runs/{run_id}"
    assert fields["request_id"] == r.headers["x-request-id"]
    text = generate_latest(metrics.registry).decode()
    assert 'route="/v1/runs/{run_id}",status="401"' in text
    assert "0198a5e2" not in text


async def test_queue_numbers(engine: Engine, team: uuid.UUID, db: AsyncEngine) -> None:
    await engine.register_agent(team, name="a", model="m", instructions="", tools=[], max_turns=1)
    for _ in range(3):
        await engine.create_run(team, agent="a", input="x")
    await metrics.measure_queue(database.sessions(db))
    text = generate_latest(metrics.registry).decode()
    assert 'stepwell_open_runs{status="queued"} 3.0' in text
