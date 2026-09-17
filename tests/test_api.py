"""The HTTP API: access control, validation and the full path of one run."""

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from stepwell import database
from stepwell.accounts import keys
from stepwell.api.app import create_app
from stepwell.engine.models import KeyScope

AGENT = {
    "model": "m",
    "tools": [
        {"name": "refund", "description": "d", "input_schema": {}, "needs_approval": True},
    ],
}


class Api:
    def __init__(self, http: httpx.AsyncClient, worker: str, manage: str) -> None:
        self.http, self.keys = http, {"worker": worker, "manage": manage}

    async def __call__(self, who: str, method: str, path: str, **body: object) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.keys[who]}"}
        return await self.http.request(method, path, headers=headers, json=body or None)


@pytest.fixture
async def api(db: AsyncEngine, team: uuid.UUID) -> AsyncIterator[Api]:
    s = database.sessions(db)
    worker, manage = [(await keys.create_key(s, team, "k", scope, by="x"))[1] for scope in KeyScope]
    transport = httpx.ASGITransport(create_app(db))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield Api(http, worker, manage)


async def test_one_run_from_start_to_finish(api: Api) -> None:
    agent = (await api("worker", "PUT", "/v1/agents/refunds", **AGENT)).json()["id"]
    created = await api("manage", "POST", "/v1/runs", agent="refunds", input="Refund order 7")
    assert created.status_code == 201
    run = created.json()["id"]

    async def claim() -> tuple[str, dict[str, Any]]:
        lease = str(uuid.uuid7())
        r = await api("worker", "POST", "/v1/worker/claim", lease_id=lease, agent_ids=[agent])
        assert r.status_code == 200
        return lease, r.json()

    async def report(lease: str, step: str, output: dict[str, object]) -> httpx.Response:
        path = f"/v1/worker/steps/{step}/report"
        return await api("worker", "POST", path, lease_id=lease, outcome="succeeded", output=output)

    lease, work = await claim()
    assert work["model_call"] == {
        "model": "m",
        "instructions": "",
        "tools": [{"name": "refund", "description": "d", "input_schema": {}}],
        "messages": [{"role": "user", "content": "Refund order 7"}],
    }
    call = {"type": "tool_use", "id": "t", "name": "refund", "input": {"order": 7}}
    r = await report(lease, work["step_id"], {"stop_reason": "tool_use", "content": [call]})
    assert r.json() is None

    [item] = (await api("manage", "GET", "/v1/inbox")).json()
    step = item["step"]["id"]
    assert (item["step"]["input"], item["run"]["id"]) == ({"order": 7}, run)
    r = await api("worker", "POST", f"/v1/steps/{step}/decision", approve=True)
    assert r.status_code == 403, "a worker must not approve its own actions"
    assert (await api("manage", "POST", f"/v1/steps/{step}/decision", approve=True)).is_success
    r = await api("manage", "POST", f"/v1/steps/{step}/decision", approve=False)
    assert r.status_code == 409

    lease, work = await claim()
    assert (work["step_id"], work["input"]) == (step, {"order": 7})
    work = (await report(lease, step, {"content": "ok"})).json()
    done = {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Refunded."}]}
    assert (await report(lease, work["step_id"], done)).json() is None
    [listed] = (await api("manage", "GET", "/v1/agents")).json()
    assert listed["name"] == "refunds" and listed["last_seen_at"] is not None
    for query, count in (("status=completed", 1), ("status=failed", 0), ("agent=other", 0)):
        assert len((await api("manage", "GET", f"/v1/runs?{query}")).json()) == count
    assert (await api("manage", "POST", f"/v1/runs/{run}/retry")).status_code == 409
    detail = (await api("manage", "GET", f"/v1/runs/{run}")).json()
    assert (detail["status"], detail["output"]) == ("completed", "Refunded.")
    assert [x["kind"] for x in detail["steps"]] == ["model", "tool", "model"]


async def test_the_models_words_are_replayed_byte_for_byte(api: Api) -> None:
    """Claude refuses a conversation in which its earlier turns were altered."""
    agent = (await api("worker", "PUT", "/v1/agents/refunds", **AGENT)).json()["id"]
    await api("manage", "POST", "/v1/runs", agent="refunds", input="x")
    body: dict[str, Any] = {"lease_id": str(uuid.uuid7())}
    work = (await api("worker", "POST", "/v1/worker/claim", agent_ids=[agent], **body)).json()
    content = [
        {"type": "thinking", "thinking": "", "signature": "zz=="},
        {"type": "text", "text": "\u00e9\u200b\U0001f600 "},
        {
            "type": "tool_use",
            "id": "t",
            "name": "gone",
            "input": {"zeta": 1.0, "a": {"b": [], "a": 2}},
        },
    ]
    output = {"stop_reason": "tool_use", "content": content}
    path = f"/v1/worker/steps/{work['step_id']}/report"
    r = await api("worker", "POST", path, outcome="succeeded", output=output, **body)
    [_, assistant, _] = r.json()["model_call"]["messages"]
    assert json.dumps(assistant["content"]) == json.dumps(content)


async def test_keys_are_checked(api: Api, db: AsyncEngine) -> None:
    assert (await api.http.get("/v1/runs")).status_code == 401
    api.keys["wrong"] = "sw_manage_nope"
    assert (await api("wrong", "GET", "/v1/runs")).status_code == 401
    assert (await api("worker", "GET", "/v1/runs")).status_code == 403
    assert (await api("manage", "PUT", "/v1/agents/a", **AGENT)).status_code == 403


async def test_bad_input_is_refused(api: Api) -> None:
    missing = uuid.uuid7()
    for expected, path, body in (
        (404, "/v1/runs", {"agent": "missing", "input": "x"}),
        (422, "/v1/runs", {"agent": "missing", "input": ""}),
        (422, "/v1/runs", {"agent": "missing", "input": "a\x00b"}),
        (422, "/v1/runs", {"agent": "missing", "input": "x", "typo": 1}),
        (404, f"/v1/steps/{missing}/decision", {"approve": True}),
        (422, f"/v1/steps/{missing}/resolution", {"resolution": "maybe"}),
    ):
        r = await api("manage", "POST", path, **body)
        assert r.status_code == expected, (path, body, r.text)


async def test_nul_characters_are_refused_not_stored(api: Api) -> None:
    body = {"lease_id": str(uuid.uuid7()), "outcome": "succeeded"}
    for output in ({"content": "a\x00b"}, {"content": [{"a\x00": 1}]}):
        path = f"/v1/worker/steps/{uuid.uuid7()}/report"
        assert (await api("worker", "POST", path, output=output, **body)).status_code == 422


async def test_health(api: Api) -> None:
    for path in ("/healthz", "/readyz"):
        assert (await api.http.get(path)).status_code == 204
