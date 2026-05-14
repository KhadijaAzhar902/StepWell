"""Kill real worker processes and check that no refund is paid twice."""

import asyncio
import os
import signal
import subprocess
import sys
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import suppress
from datetime import timedelta
from pathlib import Path

import pytest
import uvicorn
from sqlalchemy.ext.asyncio import AsyncEngine

from stepwell import database
from stepwell.accounts import keys
from stepwell.api.app import create_app
from stepwell.engine.models import KeyScope, RunStatus
from stepwell.engine.rules import Resolution
from stepwell.engine.service import Engine
from stepwell.errors import ConflictError, NotFoundError

RUNS = 12
KILLS = 6
type Start = Callable[[], subprocess.Popen[bytes]]


async def until(ready: Callable[[], bool]) -> None:
    async with asyncio.timeout(60):
        while not ready():  # noqa: ASYNC110 - other processes cannot set an event
            await asyncio.sleep(0.02)


@pytest.fixture
async def url(db: AsyncEngine) -> AsyncIterator[str]:
    app = create_app(db, lease=timedelta(seconds=2))
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    task = asyncio.create_task(server.serve())
    await until(lambda: server.started)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    await task


@pytest.fixture
async def key(db: AsyncEngine, team: uuid.UUID) -> str:
    sessions = database.sessions(db)
    return (await keys.create_key(sessions, team, "w", KeyScope.WORKER, by="x"))[1]


@pytest.fixture
def start(url: str, key: str, tmp_path: Path) -> Iterator[Start]:
    """Starts workers named 0, 1, 2 and so on."""
    script = Path(__file__).with_name("refund_worker.py")
    started: list[subprocess.Popen[bytes]] = []

    def start() -> subprocess.Popen[bytes]:
        env = {**os.environ, "STEPWELL_URL": url, "STEPWELL_API_KEY": key}
        command = [sys.executable, str(script), str(tmp_path), str(len(started))]
        started.append(subprocess.Popen(command, env=env))  # noqa: S603
        return started[-1]

    yield start
    for process in started:
        process.kill()
        process.wait()


def ledger(path: Path, event: str) -> Counter[tuple[str, int]]:
    """How often each worker recorded this event for each refund."""
    names = (p.name.split("_") for p in path.glob(f"{event}_*"))
    return Counter((key, int(worker)) for _, key, worker, _ in names)


def paid(path: Path) -> Counter[str]:
    return Counter(key for key, _ in ledger(path, "paid").elements())


def unfinished(path: Path) -> set[tuple[str, int]]:
    """Refunds that were begun but not ended, each with its worker."""
    return set(ledger(path, "begin") - ledger(path, "end"))


async def create_runs(engine: Engine, team: uuid.UUID, count: int) -> None:
    while True:
        try:
            for i in range(count):
                await engine.create_run(team, agent="refunds", input=str(i), request_key=str(i))
            return
        except NotFoundError:  # until the first worker has registered the agent
            await asyncio.sleep(0.05)


async def test_killed_workers_never_pay_twice(
    engine: Engine, team: uuid.UUID, start: Start, tmp_path: Path
) -> None:
    alive = {name: start() for name in range(3)}
    await create_runs(engine, team, RUNS)
    kills = doubts = 0
    async with asyncio.timeout(90):
        while True:
            victim = next((name for _, name in unfinished(tmp_path) if name in alive), None)
            if victim is not None and kills < KILLS:
                alive.pop(victim).kill()
                kills += 1
                alive[2 + kills] = start()
            for step, _ in await engine.inbox(team):
                if any((str(step.id), name) in unfinished(tmp_path) for name in alive):
                    continue  # its worker is slow, not dead, and will still report
                happened = str(step.id) in paid(tmp_path)
                answer = Resolution.HAPPENED if happened else Resolution.RETRY
                with suppress(ConflictError):  # a late report was faster
                    await engine.resolve(team, step.id, answer, by="sam", note=None, content=None)
                    doubts += 1
            runs = await engine.list_runs(team, limit=100)
            assert not any(r.status == RunStatus.FAILED for r in runs)
            if all(r.status == RunStatus.COMPLETED for r in runs):
                break
            await asyncio.sleep(0.05)

    payments = paid(tmp_path)
    assert set(payments.values()) == {1}, "a refund was paid twice"
    assert len(payments) == RUNS * 3
    assert kills == KILLS
    assert doubts > 0, "a kill in the middle of a refund must be noticed"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows cannot deliver SIGTERM")
async def test_sigterm_hands_runs_back_without_doubt(
    engine: Engine, team: uuid.UUID, start: Start, tmp_path: Path
) -> None:
    worker = start()
    await create_runs(engine, team, 4)
    await until(lambda: paid(tmp_path).total() >= 2)
    worker.send_signal(signal.SIGTERM)
    assert await asyncio.to_thread(worker.wait, 10) == 0
    assert await engine.inbox(team) == []
    assert {r.lease_id for r in await engine.list_runs(team, limit=10)} == {None}
