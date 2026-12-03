"""The worker's in-process HTTP health endpoint, probed by the ECS container healthcheck."""

import asyncio
import logging

from aiohttp import web

logger = logging.getLogger(__name__)


def build_health_app(ready: asyncio.Event) -> web.Application:
    """GET /health is 200 once `ready` is set, 503 otherwise."""

    async def handle_health(_: web.Request) -> web.Response:
        if ready.is_set():
            return web.Response(text="OK")
        return web.Response(status=503, text="starting")

    app = web.Application()
    app.router.add_get("/health", handle_health)
    return app


async def start_health_server(ready: asyncio.Event) -> web.AppRunner:
    """Start the health endpoint and return its runner so the caller can clean it up on shutdown."""
    runner = web.AppRunner(build_health_app(ready))
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", 8087).start()  # noqa: S104 - container-local, probed by ECS
    logger.info("Worker health endpoint listening on :%d/health", 8087)
    return runner
