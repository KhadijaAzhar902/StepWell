"""Fetches steps from Stepwell and carries them out."""

import asyncio
import logging
import random
from typing import Any

import httpx

log = logging.getLogger("stepwell")


class _RefusedError(Exception):
    def __init__(self, response: httpx.Response) -> None:
        super().__init__(f"Stepwell answered {response.status_code}: {response.text[:500]}")
        self.status = response.status_code


async def _send(http: httpx.AsyncClient, method: str, path: str, body: dict[str, Any]) -> Any:
    """Send until there is an answer. Every request here is safe to repeat."""
    delay = 0.2
    while True:
        try:
            response = await http.request(method, path, json=body)
            if response.is_success:
                return response.json()
            if response.status_code < 500 and response.status_code not in (408, 429):
                raise _RefusedError(response)
            problem = f"status {response.status_code}"
        except httpx.TransportError as error:
            problem = repr(error)
        log.warning("Stepwell is unreachable (%s), trying again", problem)
        await asyncio.sleep(delay * random.uniform(0.5, 1.5))  # noqa: S311
        delay = min(delay * 2, 10)
