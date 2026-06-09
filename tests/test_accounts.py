"""Signing in, roles, invitations and keys, through the HTTP API."""

import asyncio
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
