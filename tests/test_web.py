"""Serving the web app next to the API."""

from pathlib import Path

import httpx
from sqlalchemy.ext.asyncio import create_async_engine

from stepwell.api.app import create_app


async def test_pages_assets_and_missing_api_routes(tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("js")
    (tmp_path / "index.html").write_text("page")
    (tmp_path / "secret.txt").write_text("secret")
    db = create_async_engine("postgresql+asyncpg://nobody@localhost/none")
    transport = httpx.ASGITransport(create_app(db, web=tmp_path))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        for path in ("/", "/some-team/runs/1", "/secret.txt", "/%2e%2e/secret.txt"):
            r = await http.get(path)
            assert (r.text, r.status_code) == ("page", 200)
            assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
        assert (await http.get("/assets/app.js")).text == "js"
        assert (await http.get("/v1/nothing")).status_code == 404
