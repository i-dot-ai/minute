"""Temporal worker: one Worker per task queue, each with its own cap.

Queues: transcription (workflow tasks + DB writes + cleanup), stt (ffmpeg and Welsh),
llm (speakers, title, summary, minute generation and AI edits).
The model container runs only the cohere queue for English transcription.
"""

import asyncio
import logging
import signal
from datetime import timedelta

from temporalio.api.workflowservice.v1 import DescribeNamespaceRequest
from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleAlreadyRunningError,
    ScheduleCalendarSpec,
    ScheduleIntervalSpec,
    ScheduleOverlapPolicy,
    SchedulePolicy,
    ScheduleRange,
    ScheduleSpec,
)
from temporalio.runtime import Runtime, TelemetryConfig
from temporalio.service import RPCError, RPCStatusCode
from temporalio.worker import Worker

from common.llm.client import ModelTier, model_for
from common.sentry import init_sentry
from common.settings import Settings, get_settings
from common.workflows import activities
from common.workflows.cleanup import CleanupWorkflow
from common.workflows.metrics import MetricsWorkflow
from common.workflows.minute_version import MinuteEditWorkflow, MinuteGenerationWorkflow
from common.workflows.transcription import (
    COHERE_TASK_QUEUE,
    LLM_TASK_QUEUE,
    STT_TASK_QUEUE,
    TASK_QUEUE,
    TranscriptionWorkflow,
)
from worker.health import start_health_server

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# The server registers its namespace a moment after it starts serving. A worker that polls before it
# exists fails fatally (NamespaceNotFound), so wait for it here rather than leaving the first poll to
# a race. This covers a cold start (schema setup, then namespace registration).
NAMESPACE_WAIT_SECONDS = 300
NAMESPACE_POLL_SECONDS = 2

# Container readiness check (waits for all workers to report ready), keeps retrying until ECS terminates.
READINESS_POLL_SECONDS = 1
READINESS_LOG_SECONDS = 15

# The SDK reports worker health to the Temporal server separate from the container healthcheck.
WORKER_HEARTBEAT_INTERVAL = timedelta(seconds=30)


async def _wait_until_started(workers: list[Worker], ready: asyncio.Event) -> None:
    """Poll until every worker reports running, then set `ready`."""
    waited = 0.0
    next_log = READINESS_LOG_SECONDS
    while not all(worker.is_running for worker in workers):
        await asyncio.sleep(READINESS_POLL_SECONDS)
        waited += READINESS_POLL_SECONDS
        if waited >= next_log:
            logger.info("Waiting for all workers to report running (%.0fs elapsed)", waited)
            next_log += READINESS_LOG_SECONDS
    ready.set()
    logger.info("All workers started; /health now reports ready")


async def _wait_for_namespace(client: Client, namespace: str) -> None:
    """Block until the namespace exists, or give up after NAMESPACE_WAIT_SECONDS."""
    waited = 0
    while True:
        try:
            await client.workflow_service.describe_namespace(DescribeNamespaceRequest(namespace=namespace))
            return
        except RPCError as e:
            # NOT_FOUND: the namespace isn't registered yet. UNAVAILABLE: the server isn't up yet.
            if e.status not in (RPCStatusCode.NOT_FOUND, RPCStatusCode.UNAVAILABLE):
                raise
        if waited >= NAMESPACE_WAIT_SECONDS:
            msg = f"Temporal namespace {namespace!r} did not appear within {NAMESPACE_WAIT_SECONDS}s"
            raise RuntimeError(msg)
        logger.info("Waiting for Temporal namespace %s", namespace)
        await asyncio.sleep(NAMESPACE_POLL_SECONDS)
        waited += NAMESPACE_POLL_SECONDS


async def _ensure_cleanup_schedule(client: Client) -> None:
    try:
        await client.create_schedule(
            "daily-cleanup",
            Schedule(
                action=ScheduleActionStartWorkflow(CleanupWorkflow.run, id="daily-cleanup", task_queue=TASK_QUEUE),
                spec=ScheduleSpec(calendars=[ScheduleCalendarSpec(hour=[ScheduleRange(23)])], time_zone_name="UTC"),
                policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP, catchup_window=timedelta(days=1)),
            ),
        )
    except ScheduleAlreadyRunningError:
        return  # Leave operator changes, including pauses, untouched on worker restarts.
    logger.info("Created active daily-cleanup schedule for 23:00 UTC")


async def _ensure_metrics_schedule(client: Client) -> None:
    try:
        await client.create_schedule(
            "temporal-metrics",
            Schedule(
                action=ScheduleActionStartWorkflow(MetricsWorkflow.run, id="temporal-metrics", task_queue=TASK_QUEUE),
                spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=timedelta(minutes=1))]),
                # A metrics run is only useful if it is the current one; skip a backlog rather than
                # replaying stale frames
                policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP, catchup_window=timedelta(minutes=1)),
            ),
        )
    except ScheduleAlreadyRunningError:
        return
    logger.info("Created active temporal-metrics schedule (every 1 minute)")


async def main() -> None:
    settings = get_settings()

    runtime = Runtime(telemetry=TelemetryConfig(), worker_heartbeat_interval=WORKER_HEARTBEAT_INTERVAL)
    ready = asyncio.Event()
    health_runner = await start_health_server(ready)
    try:
        client = await Client.connect(settings.TEMPORAL_ADDRESS, namespace=settings.TEMPORAL_NAMESPACE, runtime=runtime)
        await _wait_for_namespace(client, settings.TEMPORAL_NAMESPACE)
        if settings.COHERE_PYTHON:
            # Poll only the English queue. One activity owns the entire GPU until it exits.
            worker = Worker(
                client,
                task_queue=COHERE_TASK_QUEUE,
                activities=[activities.transcribe.transcribe],
                max_concurrent_activities=1,
            )
            await _serve([worker], ready)
            return

        await _ensure_cleanup_schedule(client)
        await _ensure_metrics_schedule(client)

        await _run_workers(settings, client, ready)
    finally:
        await health_runner.cleanup()


async def _run_workers(settings: Settings, client: Client, ready: asyncio.Event) -> None:
    llm_cap = max(settings.LLM_MAX_CONCURRENCY, 1)
    # One Worker per task queue. Slots per queue = that resource's cap in this process;
    # extra tasks wait on the server (no timeout is consumed while waiting).
    workers = [
        Worker(
            client,
            task_queue=TASK_QUEUE,
            workflows=[
                TranscriptionWorkflow,
                MinuteGenerationWorkflow,
                MinuteEditWorkflow,
                CleanupWorkflow,
                MetricsWorkflow,
            ],
            activities=activities.WORKFLOW_QUEUE_ACTIVITIES,
        ),
        Worker(
            client,
            task_queue=STT_TASK_QUEUE,
            activities=activities.STT_ACTIVITIES,
            max_concurrent_activities=settings.STT_MAX_CONCURRENCY,
        ),
        Worker(
            client,
            task_queue=LLM_TASK_QUEUE,
            activities=activities.LLM_ACTIVITIES,
            max_concurrent_activities=llm_cap,
        ),
    ]
    logger.info(
        "Temporal worker on %s: queues %s, %s (STT cap %d), %s (LLM cap %d)",
        settings.TEMPORAL_ADDRESS,
        TASK_QUEUE,
        STT_TASK_QUEUE,
        settings.STT_MAX_CONCURRENCY,
        LLM_TASK_QUEUE,
        llm_cap,
    )
    logger.info(
        "LLM provider: %s, primary model: %s, lightweight model: %s",
        settings.LLM_PROVIDER,
        model_for(ModelTier.PRIMARY),
        model_for(ModelTier.LIGHTWEIGHT),
    )

    await _serve(workers, ready)


async def _serve(workers: list[Worker], ready: asyncio.Event) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    runs = [asyncio.create_task(worker.run()) for worker in workers]
    stopper = asyncio.create_task(stop.wait())
    readiness = asyncio.create_task(_wait_until_started(workers, ready))
    try:
        finished, _ = await asyncio.wait([*runs, stopper], return_when=asyncio.FIRST_COMPLETED)
        if not stopper.done():
            # A worker stopped on its own; it never should while we are running. Fail loudly so the
            # process exits non-zero and the orchestrator replaces it rather than leaving a dead worker.
            for task in finished:
                if task.exception() is not None:
                    logger.error("Temporal worker failed: %s", task.exception())
            msg = "A Temporal worker exited unexpectedly"
            raise RuntimeError(msg)
    finally:
        ready.clear()
        readiness.cancel()
        stopper.cancel()
        await asyncio.gather(readiness, return_exceptions=True)
        # shutdown() tells the SDK to stop polling and cancel in-flight activities; a cancelled
        # attempt is reported to the server as retryable, so Temporal re-runs it on another worker.
        logger.info("Shutting down; cancelling in-flight activities (Temporal re-runs them elsewhere)")
        await asyncio.gather(*(worker.shutdown() for worker in workers))
        await asyncio.gather(*runs, return_exceptions=True)


if __name__ == "__main__":
    init_sentry()
    asyncio.run(main())
