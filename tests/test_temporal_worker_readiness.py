"""The worker's HTTP health endpoint and the startup gate that flips it to ready.

/health gates ECS rolling deploys (503 until every worker has started, then 200) and doubles as a
process-liveness probe: if the process or event loop dies, the socket simply stops answering.
"""

import asyncio
from types import SimpleNamespace

import pytest
from aiohttp.test_utils import TestClient, TestServer

from worker import temporal_worker
from worker.health import build_health_app


def _worker(*, running: bool) -> SimpleNamespace:
    return SimpleNamespace(is_running=running)


@pytest.mark.asyncio
async def test_wait_until_started_marks_ready_once_all_running(monkeypatch):
    monkeypatch.setattr(temporal_worker, "READINESS_POLL_SECONDS", 0.01)
    ready = asyncio.Event()
    workers = [_worker(running=True), _worker(running=True)]
    await temporal_worker._wait_until_started(workers, ready)  # noqa: SLF001
    assert ready.is_set()


@pytest.mark.asyncio
async def test_wait_until_started_waits_for_a_late_worker(monkeypatch):
    """A worker that starts late is still caught: we never give up on an app-side timeout."""
    monkeypatch.setattr(temporal_worker, "READINESS_POLL_SECONDS", 0.01)
    ready = asyncio.Event()
    late = _worker(running=False)
    workers = [_worker(running=True), late]

    waiter = asyncio.create_task(temporal_worker._wait_until_started(workers, ready))  # noqa: SLF001

    # While the worker is down, readiness must not fire.
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(asyncio.shield(waiter), timeout=0.05)
    assert not ready.is_set()

    # Once it comes up, the still-running poll catches it and flips ready.
    late.is_running = True
    await asyncio.wait_for(waiter, timeout=1)
    assert ready.is_set()


@pytest.mark.asyncio
async def test_health_returns_503_before_ready_and_200_after():
    ready = asyncio.Event()
    app = build_health_app(ready)
    async with TestClient(TestServer(app)) as client:
        resp = await client.get("/health")
        assert resp.status == 503

        ready.set()
        resp = await client.get("/health")
        assert resp.status == 200
        assert await resp.text() == "OK"
