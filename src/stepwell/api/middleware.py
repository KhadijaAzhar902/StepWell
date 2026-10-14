"""What happens around every request: a size limit, timing and one log line."""

import logging
import time
import uuid

from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .. import metrics

log = logging.getLogger("stepwell.requests")

MAX_BODY = 5_000_000
_QUIET = {"/healthz", "/readyz"}


class Requests:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request_id, start, status, size = uuid.uuid4().hex, time.perf_counter(), 500, 0

        async def limited() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_BODY:
                raise HTTPException(413, "This request is too large.")
            return message

        async def tagged(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message["headers"] = [*message["headers"], (b"x-request-id", request_id.encode())]
            await send(message)

        try:
            await self._app(scope, limited, tagged)
        finally:
            seconds = time.perf_counter() - start
            # The route's pattern, not the address, so that ids do not multiply the series.
            route = getattr(scope.get("route"), "path", "none")
            metrics.requests.labels(scope["method"], route, status).observe(seconds)
            if route not in _QUIET:
                log.info(
                    "request",
                    extra={
                        "request_id": request_id,
                        "method": scope["method"],
                        "route": route,
                        "status": status,
                        "ms": round(seconds * 1000, 1),
                    },
                )
