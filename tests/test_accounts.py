"""Signing in, roles, invitations and keys, through the HTTP API."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from stepwell.api.app import create_app

PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def quick_hashes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("stepwell.accounts.passwords._LOG_N", 4)


class Browser:
    """One person's browser, with their cookie and chosen team."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self.http, self.team = http, ""

    async def __call__(self, method: str, path: str, **body: Any) -> httpx.Response:
        headers = {"X-Stepwell": "1"} | ({"Stepwell-Team": self.team} if self.team else {})
        return await self.http.request(method, path, json=body or None, headers=headers)

    async def sign_up(self, email: str, **more: str) -> httpx.Response:
        r = await self("POST", "/v1/sign-up", email=email, name="N", password=PASSWORD, **more)
        if r.is_success:
            self.team = (await self("GET", "/v1/me")).json()["teams"][0]["id"]
        return r


type Open = Callable[[], Awaitable[Browser]]


@pytest.fixture
async def browser(db: AsyncEngine) -> AsyncIterator[Open]:
    app = create_app(db)
    opened: list[httpx.AsyncClient] = []

    async def open_browser() -> Browser:
        http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="https://test", timeout=60
        )
        opened.append(http)
        return Browser(http)

    yield open_browser
    for http in opened:
        await http.aclose()


async def join(admin: Browser, new: Browser, email: str, role: str) -> None:
    token = (await admin("POST", "/v1/invitations", email=email, role=role)).json()["token"]
    assert (await new.sign_up(email, invitation=token)).is_success


async def test_sign_up_in_and_out(browser: Open) -> None:
    sam = await browser()
    r = await sam.sign_up("Sam@Example.com", team="Acme")
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    me = (await sam("GET", "/v1/me")).json()
    assert (me["email"], me["teams"][0]["name"]) == ("sam@example.com", "Acme")
    assert me["teams"][0]["role"] == "admin"
    assert (await (await browser()).sign_up("sam@example.com")).status_code == 409

    stolen = dict(sam.http.cookies)
    assert (await sam("POST", "/v1/sign-out")).is_success
    sam.http.cookies.update(stolen)
    assert (await sam("GET", "/v1/me")).status_code == 401, "sign-out must end the session itself"
    sam.http.cookies.clear()
    assert (await sam("POST", "/v1/sign-in", email="sam@example.com", password="x")).is_error
    r = await sam("POST", "/v1/sign-in", email="SAM@example.com", password=PASSWORD)
    assert r.is_success


async def test_password_guessing_is_slowed_down(browser: Open) -> None:
    web = await browser()

    async def guess() -> int:
        body = {"email": "sam@example.com", "password": "guess"}
        return (await web("POST", "/v1/sign-in", **body)).status_code

    codes = await asyncio.gather(*(guess() for _ in range(13)))
    assert sorted(codes) == [403] * 10 + [429] * 3


async def test_changing_a_password_signs_out_other_browsers(browser: Open) -> None:
    here, there = await browser(), await browser()
    await here.sign_up("sam@example.com")
    body = {"email": "sam@example.com", "password": PASSWORD}
    assert (await there("POST", "/v1/sign-in", **body)).is_success
    new = "a different long password"
    assert (await here("POST", "/v1/me/password", old="wrong", new=new)).status_code == 403
    assert (await here("POST", "/v1/me/password", old=PASSWORD, new=new)).is_success
    assert (await here("GET", "/v1/me")).is_success
    assert (await there("GET", "/v1/me")).status_code == 401


async def test_each_role_can_do_only_its_part(browser: Open) -> None:
    admin, approver, viewer = [await browser() for _ in range(3)]
    await admin.sign_up("admin@example.com")
    await join(admin, approver, "approver@example.com", "approver")
    await join(admin, viewer, "viewer@example.com", "viewer")
    step = f"/v1/steps/{uuid.uuid7()}/decision"
    for person, runs, decide, manage in (
        (viewer, 200, 403, 403),
        (approver, 200, 404, 403),
        (admin, 200, 404, 200),
    ):
        assert (await person("GET", "/v1/runs")).status_code == runs
        assert (await person("POST", step, approve=True)).status_code == decide
        assert (await person("GET", "/v1/keys")).status_code == manage
    stranger = await browser()
    await stranger.sign_up("stranger@example.com")
    stranger.team = admin.team
    assert (await stranger("GET", "/v1/runs")).status_code == 404


async def test_an_invitation_works_once_and_only_for_its_email(browser: Open) -> None:
    admin, sam, eve = [await browser() for _ in range(3)]
    await admin.sign_up("admin@example.com", team="Acme")
    body = {"email": "Sam@example.com", "role": "viewer"}
    token = (await admin("POST", "/v1/invitations", **body)).json()["token"]
    seen = (await sam("POST", "/v1/invitations/look-up", token=token)).json()
    assert seen == {"team": "Acme", "email": "sam@example.com", "role": "viewer"}
    assert (await eve.sign_up("eve@example.com", invitation=token)).status_code == 403
    assert (await eve.sign_up("eve@example.com")).is_success, "the failure must leave no account"
    assert (await eve("POST", "/v1/invitations/accept", token=token)).status_code == 403
    assert (await sam.sign_up("sam@example.com")).is_success
    assert (await sam("POST", "/v1/invitations/accept", token=token)).is_success
    assert (await sam("POST", "/v1/invitations/accept", token=token)).status_code == 403
    assert len((await sam("GET", "/v1/me")).json()["teams"]) == 2


async def test_a_team_always_keeps_an_admin(browser: Open) -> None:
    a, b = await browser(), await browser()
    await a.sign_up("a@example.com")
    await join(a, b, "b@example.com", "admin")
    ids = {m["email"]: m["id"] for m in (await a("GET", "/v1/members")).json()}
    codes = await asyncio.gather(
        *(
            p("PUT", f"/v1/members/{ids[p_id]}", role="viewer")
            for p, p_id in ((a, "b@example.com"), (b, "a@example.com"))
        )
    )
    assert sorted(r.status_code for r in codes)[0] == 204
    roles = [m["role"] for m in (await a("GET", "/v1/members")).json()]
    assert roles.count("admin") == 1


async def test_keys_can_be_revoked_and_are_audited(browser: Open) -> None:
    admin = await browser()
    await admin.sign_up("admin@example.com")
    key = (await admin("POST", "/v1/keys", name="ci", scope="manage")).json()
    program = await browser()
    program.http.headers["Authorization"] = f"Bearer {key['secret']}"
    assert (await program("GET", "/v1/runs")).is_success
    assert (await program("GET", "/v1/keys")).status_code == 403, "a key must not make more keys"
    [listed] = (await admin("GET", "/v1/keys")).json()
    assert "secret" not in listed
    assert (await admin("DELETE", f"/v1/keys/{key['id']}")).is_success
    assert (await program("GET", "/v1/runs")).status_code == 401
    log = (await admin("GET", "/v1/audit")).json()
    assert [(e["actor"], e["action"]) for e in log] == [
        ("admin@example.com", "key.revoked"),
        ("admin@example.com", "key.created"),
        ("admin@example.com", "team.created"),
    ]


async def test_settings_hide_the_slack_address(browser: Open) -> None:
    admin = await browser()
    await admin.sign_up("admin@example.com", team="Acme")
    hook = "https://hooks.slack.com/services/T/B/secret"
    r = await admin("PATCH", "/v1/settings", slack_webhook=hook, retention_days=30)
    assert r.json() == {
        "name": "Acme",
        "monthly_token_limit": None,
        "retention_days": 30,
        "slack_connected": True,
    }
    assert "secret" not in (await admin("GET", "/v1/audit")).text
    for bad in ("http://169.254.169.254/", "https://hooks.slack.com.evil.test/services/x"):
        assert (await admin("PATCH", "/v1/settings", slack_webhook=bad)).status_code == 422


async def test_other_sites_cannot_use_the_cookie(browser: Open) -> None:
    sam = await browser()
    await sam.sign_up("sam@example.com")
    headers = {"Stepwell-Team": sam.team}
    r = await sam.http.post("/v1/keys", json={"name": "x", "scope": "manage"}, headers=headers)
    assert r.status_code == 403


async def test_every_route_needs_a_caller_unless_listed_here(db: AsyncEngine) -> None:
    public = {
        *("/healthz", "/readyz", "/v1/sign-up", "/v1/sign-in", "/v1/sign-out"),
        "/v1/invitations/look-up",
    }
    app = create_app(db)
    transport = httpx.ASGITransport(app)
    checked = 0
    async with httpx.AsyncClient(transport=transport, base_url="https://test") as http:
        for path, operations in app.openapi()["paths"].items():
            for method in operations:
                if path in public:
                    continue
                url = path.replace("{", "").replace("}", "")
                url = "/".join(
                    str(uuid.uuid7()) if part.endswith("_id") else part for part in url.split("/")
                )
                headers = {"X-Stepwell": "1", "Stepwell-Team": str(uuid.uuid7())}
                r = await http.request(method.upper(), url, headers=headers, json={})
                assert r.status_code == 401, (method, path, r.text)
                checked += 1
    assert checked > 20
