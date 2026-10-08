"""Small jobs that every server repeats. Running several servers is safe."""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .alerts import send_due
from .cleanup import clean_up
from .metrics import job_failures, measure_queue

log = logging.getLogger(__name__)


@asynccontextmanager
async def background_jobs(
    sessions: async_sessionmaker[AsyncSession], public_url: str
) -> AsyncIterator[None]:
    async with httpx.AsyncClient(timeout=10) as http:
        tasks = [
            asyncio.create_task(_repeat("alerts", 5, lambda: send_due(sessions, http, public_url))),
            asyncio.create_task(_repeat("clean-up", 3600, lambda: clean_up(sessions))),
            asyncio.create_task(_repeat("metrics", 15, lambda: measure_queue(sessions))),
        ]
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


async def _repeat(name: str, seconds: float, job: Callable[[], Awaitable[object]]) -> None:
    while True:
        try:
            await job()
        except Exception:
            job_failures.labels(name).inc()
            log.exception("the %s job failed and will be tried again", name)
        await asyncio.sleep(seconds)
