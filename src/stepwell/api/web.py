"""Serving the web app."""

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.staticfiles import StaticFiles

_HEADERS = {
    "Cache-Control": "no-cache",
    # Styles are allowed inline because React sets the height of the chart bars.
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; "
    "frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def serve_web(app: FastAPI, folder: Path) -> None:
    """Serve the built app. Add it last, because it answers every other address."""
    app.mount("/assets", StaticFiles(directory=folder / "assets"))
    icon = folder / "favicon.svg"

    @app.get("/{path:path}", include_in_schema=False)
    async def page(path: str, request: Request) -> FileResponse:
        if path.startswith("v1/"):
            raise HTTPException(404)
        # The browser app works out which page the address means.
        file = icon if path == icon.name else folder / "index.html"
        return FileResponse(file, headers=_HEADERS)
