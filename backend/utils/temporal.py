import asyncio
import logging
from datetime import timedelta
from typing import Any
from uuid import UUID

from temporalio.client import WorkflowExecutionStatus
from temporalio.common import SearchAttributePair, TypedSearchAttributes
from temporalio.service import RPCError, RPCStatusCode

from common.temporal_client import get_temporal_client
from common.workflows import search_attributes as sa
from common.workflows.minute_version import MinuteEditInput, MinuteEditWorkflow, MinuteGenerationWorkflow
from common.workflows.minute_version import workflow_id as minute_version_workflow_id
from common.workflows.question_answer import QuestionAnswerWorkflow
from common.workflows.question_answer import workflow_id as question_answer_workflow_id
from common.workflows.transcription import TASK_QUEUE, TranscriptionWorkflow, workflow_id

# On a cold start the Temporal server registers its namespace a moment after it starts serving; a
# start inside that window fails with NamespaceNotFound. Retry briefly, which is safe because a
# NOT_FOUND means nothing was created. We do not retry UNAVAILABLE: there a lost response could mean
# the workflow did start, and re-starting it would hit the id-conflict policy instead.
_NAMESPACE_RETRY_ATTEMPTS = 10
_NAMESPACE_RETRY_DELAY_SECONDS = 1.0
logger = logging.getLogger(__name__)


async def _start_workflow(
    workflow: Any,
    *args: Any,
    workflow_id: str,
    user_id: UUID,
    transcription_id: UUID,
    minute_id: UUID | None = None,
    minute_version_id: UUID | None = None,
) -> None:
    """Start a run, tolerating the namespace-not-registered-yet window on a cold deploy."""
    client = await get_temporal_client()
    for attempt in range(1, _NAMESPACE_RETRY_ATTEMPTS + 1):
        try:
            await client.start_workflow(
                workflow,
                args=args,
                id=workflow_id,
                task_queue=TASK_QUEUE,
                search_attributes=TypedSearchAttributes(
                    [
                        SearchAttributePair(key, str(value))
                        for key, value in (
                            (sa.USER_ID, user_id),
                            (sa.TRANSCRIPTION_ID, transcription_id),
                            (sa.MINUTE_ID, minute_id),
                            (sa.MINUTE_VERSION_ID, minute_version_id),
                        )
                        if value is not None
                    ]
                ),
            )
            return
        except RPCError as exc:
            if exc.status != RPCStatusCode.NOT_FOUND or attempt == _NAMESPACE_RETRY_ATTEMPTS:
                raise
            await asyncio.sleep(_NAMESPACE_RETRY_DELAY_SECONDS)


async def start_transcription_workflow(
    transcription_id: UUID, minute_id: UUID, *, user_id: UUID, minute_version_id: UUID, language: str = "en"
) -> None:
    """Start the run. Default conflict policy: a start while a run is still open raises."""
    await _start_workflow(
        TranscriptionWorkflow.run,
        str(minute_id),
        language,
        workflow_id=workflow_id(str(transcription_id)),
        user_id=user_id,
        transcription_id=transcription_id,
        minute_id=minute_id,
        minute_version_id=minute_version_id,
    )


async def transcription_workflow_running(transcription_id: UUID) -> bool:
    """A failed DB row can precede workflow closure; never reset it while that run is still open."""
    client = await get_temporal_client()
    try:
        description = await client.get_workflow_handle(workflow_id(str(transcription_id))).describe()
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:
            return False  # failed before enqueue, or its closed history has expired
        raise
    return description.status == WorkflowExecutionStatus.RUNNING


async def start_minute_generation_workflow(
    minute_version_id: UUID, *, user_id: UUID, transcription_id: UUID, minute_id: UUID
) -> None:
    await _start_workflow(
        MinuteGenerationWorkflow.run,
        str(minute_version_id),
        workflow_id=minute_version_workflow_id(str(minute_version_id)),
        user_id=user_id,
        transcription_id=transcription_id,
        minute_id=minute_id,
        minute_version_id=minute_version_id,
    )


async def start_question_answer_workflow(question_id: UUID, *, user_id: UUID, transcription_id: UUID) -> None:
    try:
        await _start_workflow(
            QuestionAnswerWorkflow.run,
            str(question_id),
            workflow_id=question_answer_workflow_id(str(question_id)),
            user_id=user_id,
            transcription_id=transcription_id,
        )
    except (RPCError, ConnectionError, TimeoutError) as exc:
        if isinstance(exc, RPCError) and exc.status not in (
            RPCStatusCode.UNAVAILABLE,
            RPCStatusCode.DEADLINE_EXCEEDED,
            RPCStatusCode.UNKNOWN,
        ):
            raise
        # Each question has a new workflow ID, so an existing run proves the start was accepted.
        try:
            client = await get_temporal_client()
            await client.get_workflow_handle(question_answer_workflow_id(str(question_id))).describe(
                rpc_timeout=timedelta(seconds=5)
            )
        except Exception:  # noqa: BLE001 # Even NOT_FOUND can precede a delayed start completing.
            logger.warning("Question workflow start could not be confirmed; leaving the job queued for cleanup")


async def start_minute_edit_workflow(
    minute_version_id: UUID,
    source_minute_version_id: UUID,
    *,
    user_id: UUID,
    transcription_id: UUID,
    minute_id: UUID,
) -> None:
    params = MinuteEditInput(
        minute_version_id=str(minute_version_id), source_minute_version_id=str(source_minute_version_id)
    )
    await _start_workflow(
        MinuteEditWorkflow.run,
        params,
        workflow_id=minute_version_workflow_id(str(minute_version_id)),
        user_id=user_id,
        transcription_id=transcription_id,
        minute_id=minute_id,
        minute_version_id=minute_version_id,
    )
