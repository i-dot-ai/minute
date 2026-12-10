"""Only closed or missing workflows may have their database rows reset for a retry."""

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from temporalio.client import WorkflowExecutionStatus
from temporalio.service import RPCError, RPCStatusCode

from backend.utils import temporal
from common.workflows.question_answer import workflow_id as question_workflow_id
from common.workflows.transcription import workflow_id


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "cy"])
async def test_start_transcription_passes_language_without_losing_metadata(monkeypatch, language):
    client = SimpleNamespace(start_workflow=AsyncMock())
    monkeypatch.setattr(temporal, "get_temporal_client", AsyncMock(return_value=client))
    tid, mid, uid, vid = [uuid.uuid4() for _ in range(4)]
    await temporal.start_transcription_workflow(tid, mid, user_id=uid, minute_version_id=vid, language=language)
    client.start_workflow.assert_awaited_once()
    kwargs = client.start_workflow.call_args.kwargs
    assert kwargs["args"] == (str(mid), language)
    assert kwargs["id"] == workflow_id(str(tid))
    assert {pair.key.name: pair.value for pair in kwargs["search_attributes"]} == {
        "UserId": str(uid),
        "TranscriptionId": str(tid),
        "MinuteId": str(mid),
        "MinuteVersionId": str(vid),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("status", list(WorkflowExecutionStatus))
async def test_transcription_workflow_running_checks_latest_run(monkeypatch, status):
    transcription_id = uuid.uuid4()
    describe = AsyncMock(return_value=SimpleNamespace(status=status))
    client = Mock()
    client.get_workflow_handle.return_value.describe = describe
    monkeypatch.setattr(temporal, "get_temporal_client", AsyncMock(return_value=client))
    assert await temporal.transcription_workflow_running(transcription_id) is (
        status == WorkflowExecutionStatus.RUNNING
    )
    client.get_workflow_handle.assert_called_once_with(workflow_id(str(transcription_id)))


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [RPCStatusCode.NOT_FOUND, RPCStatusCode.UNAVAILABLE])
async def test_only_missing_workflows_allow_retry_on_rpc_error(monkeypatch, status):
    error = RPCError("workflow unavailable", status, b"")
    client = Mock()
    client.get_workflow_handle.return_value.describe = AsyncMock(side_effect=error)
    monkeypatch.setattr(temporal, "get_temporal_client", AsyncMock(return_value=client))
    if status == RPCStatusCode.NOT_FOUND:
        assert await temporal.transcription_workflow_running(uuid.uuid4()) is False
    else:
        with pytest.raises(RPCError):
            await temporal.transcription_workflow_running(uuid.uuid4())


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [RPCStatusCode.NOT_FOUND, RPCStatusCode.UNAVAILABLE])
async def test_indexed_start_still_only_retries_namespace_not_found(monkeypatch, status):
    error = RPCError("start failed", status, b"")
    client = SimpleNamespace(start_workflow=AsyncMock(side_effect=[error, None]))
    sleep = AsyncMock()
    monkeypatch.setattr(temporal, "get_temporal_client", AsyncMock(return_value=client))
    monkeypatch.setattr(temporal.asyncio, "sleep", sleep)
    ids = [uuid.uuid4() for _ in range(4)]
    if status == RPCStatusCode.NOT_FOUND:
        await temporal.start_transcription_workflow(ids[0], ids[1], user_id=ids[2], minute_version_id=ids[3])
        assert client.start_workflow.await_count == 2
        assert client.start_workflow.await_args_list[0] == client.start_workflow.await_args_list[1]
        sleep.assert_awaited_once()
    else:
        with pytest.raises(RPCError):
            await temporal.start_transcription_workflow(ids[0], ids[1], user_id=ids[2], minute_version_id=ids[3])
        client.start_workflow.assert_awaited_once()
        sleep.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "start_status", [RPCStatusCode.UNAVAILABLE, RPCStatusCode.DEADLINE_EXCEEDED, RPCStatusCode.UNKNOWN]
)
@pytest.mark.parametrize("outcome", ["running", "completed", "unknown", "missing"])
async def test_lost_start_response_is_confirmed_without_starting_twice(monkeypatch, outcome, start_status):
    start_error = RPCError("Start response lost", start_status, b"")
    describe = AsyncMock(return_value=SimpleNamespace(status=WorkflowExecutionStatus.RUNNING))
    if outcome == "completed":
        describe.return_value.status = WorkflowExecutionStatus.COMPLETED
    elif outcome in ("missing", "unknown"):
        describe.side_effect = RPCError(
            "Cannot describe", RPCStatusCode.NOT_FOUND if outcome == "missing" else RPCStatusCode.UNAVAILABLE, b""
        )
    client = SimpleNamespace(
        start_workflow=AsyncMock(side_effect=start_error),
        get_workflow_handle=Mock(return_value=SimpleNamespace(describe=describe)),
    )
    monkeypatch.setattr(temporal, "get_temporal_client", AsyncMock(return_value=client))
    qid, uid, tid = [uuid.uuid4() for _ in range(3)]
    await temporal.start_question_answer_workflow(qid, user_id=uid, transcription_id=tid)
    client.start_workflow.assert_awaited_once()
    client.get_workflow_handle.assert_called_once_with(question_workflow_id(str(qid)))
    describe.assert_awaited_once()
    assert {pair.key.name: pair.value for pair in client.start_workflow.call_args.kwargs["search_attributes"]} == {
        "UserId": str(uid),
        "TranscriptionId": str(tid),
    }
