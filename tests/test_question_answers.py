"""Cited, independent transcript answers and the API/worker boundary."""

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import pytest_asyncio
from sqlalchemy.exc import OperationalError
from sqlmodel import delete, select, update
from sqlmodel.ext.asyncio.session import AsyncSession
from temporalio.api.failure.v1 import Failure
from temporalio.client import WorkflowFailureError
from temporalio.converter import DefaultFailureConverter, PayloadConverter
from temporalio.exceptions import ApplicationError
from temporalio.service import RPCError, RPCStatusCode
from temporalio.testing import ActivityEnvironment, WorkflowEnvironment
from temporalio.worker import Worker

from common.auth import get_user_info
from common.database.postgres_database import async_engine
from common.database.postgres_models import JobStatus, QuestionAnswer, Transcription
from common.llm.client import FastOrBestLLM
from common.prompts import get_citations_prompt
from common.services import question_answer_service as service
from common.templates import citations
from common.workflows.activities import cleanup
from common.workflows.activities.question_answer import fail_question_answer, generate_question_answer
from common.workflows.question_answer import QuestionAnswerWorkflow
from common.workflows.transcription import LLM_TASK_QUEUE, TASK_QUEUE
from tests.utils import get_or_create_user, get_test_client

TRANSCRIPT = [{"speaker": "Alex", "text": "Delivery is Friday.", "start_time": 0.0, "end_time": 2.0}]


@pytest.mark.asyncio
async def test_answer_uses_general_citation_process_and_transcript_block_indexes(monkeypatch):
    transcript = [
        *TRANSCRIPT,
        {**TRANSCRIPT[0], "speaker": "Sam", "text": "We agreed Friday."},
        {**TRANSCRIPT[0], "text": "I own delivery."},
    ]
    draft = "## Delivery\n\n- **Owner:** Alex.\n- **When:** Friday."
    cited = "Here are the citations.\n\n## Delivery\n\n- **Owner:** Alex `[2]`.\n- **When:** Friday `[0][1]`."
    draft_chatbot = AsyncMock()
    draft_chatbot.chat.return_value = draft
    citation_chatbot = AsyncMock()
    citation_chatbot.chat.return_value = cited
    draft_factory = Mock(return_value=draft_chatbot)
    citation_factory = Mock(return_value=citation_chatbot)
    monkeypatch.setattr(service, "create_default_chatbot", draft_factory)
    monkeypatch.setattr(citations, "create_default_chatbot", citation_factory)

    answer = await service.generate_answer(transcript, "When is delivery and who owns it?")

    assert answer == "## Delivery\n\n- **Owner:** Alex [2].\n- **When:** Friday [0-1]."
    draft_factory.assert_called_once_with(FastOrBestLLM.BEST)
    citation_factory.assert_called_once_with(FastOrBestLLM.FAST)
    messages = draft_chatbot.chat.call_args.args[0]
    assert len(messages) == 3
    assert "in Markdown" in messages[0]["content"]
    assert TRANSCRIPT[0]["text"] in messages[1]["content"]
    assert messages[2]["content"] == "Question or search term: When is delivery and who owns it?"
    citation_messages = citation_chatbot.chat.call_args.args[0]
    assert citation_messages == get_citations_prompt(draft, transcript)
    assert "[0] Alex: Delivery is Friday." in citation_messages[0]["content"]
    assert "[1] Sam: We agreed Friday." in citation_messages[0]["content"]
    assert "[2] Alex: I own delivery." in citation_messages[0]["content"]


@pytest.mark.asyncio
@pytest.mark.parametrize("cited", ["Delivery is Friday.", "Delivery is Friday [99]."])
async def test_answer_has_no_extra_citation_validation_beyond_general(monkeypatch, cited):
    chatbot = AsyncMock()
    chatbot.chat.return_value = "Delivery is Friday."
    monkeypatch.setattr(service, "create_default_chatbot", lambda _: chatbot)
    citation_chatbot = AsyncMock()
    citation_chatbot.chat.return_value = cited
    monkeypatch.setattr(citations, "create_default_chatbot", lambda _: citation_chatbot)

    assert await service.generate_answer(TRANSCRIPT, "When?") == cited


@pytest.mark.asyncio
async def test_unanswerable_question_does_not_invent_citations(monkeypatch):
    chatbot = AsyncMock()
    chatbot.chat.return_value = service.NO_ANSWER
    monkeypatch.setattr(service, "create_default_chatbot", lambda _: chatbot)
    add_citations = AsyncMock()
    monkeypatch.setattr(service, "add_citations_to_minute", add_citations)
    assert await service.generate_answer(TRANSCRIPT, "What was the budget?") == service.NO_ANSWER
    chatbot.chat.assert_awaited_once()
    add_citations.assert_not_awaited()


@pytest_asyncio.fixture
async def transcripts():
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        own = await get_or_create_user(session, get_user_info(None).email.lower())
        foreign = await get_or_create_user(session, "qa-foreign@example.com")
        rows = [
            Transcription(user_id=own.id, status=JobStatus.COMPLETED, dialogue_entries=TRANSCRIPT),
            Transcription(user_id=foreign.id, status=JobStatus.COMPLETED, dialogue_entries=TRANSCRIPT),
            Transcription(user_id=own.id, status=JobStatus.IN_PROGRESS),
        ]
        session.add_all(rows)
        await session.commit()
        ids = [row.id for row in rows]
    yield ids
    async with AsyncSession(async_engine) as session:
        await session.exec(delete(Transcription).where(Transcription.id.in_(ids)))
        await session.commit()


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("fails", [False, True])
async def test_question_api_and_workflow(transcripts, monkeypatch, fails):
    own, foreign, processing = transcripts
    generated = AsyncMock(
        return_value="- **Delivery:** Friday [0].",
        side_effect=ValueError("Generation failed") if fails else None,
    )
    monkeypatch.setattr(service, "generate_answer", generated)
    async with await WorkflowEnvironment.start_time_skipping() as env:
        handles = []

        async def start(question_id, **_metadata):
            handles.append(
                await env.client.start_workflow(
                    QuestionAnswerWorkflow.run, str(question_id), id=str(uuid.uuid4()), task_queue=TASK_QUEUE
                )
            )

        monkeypatch.setattr("backend.api.routes.questions.temporal.start_question_answer_workflow", start)
        async with (
            Worker(
                env.client, task_queue=TASK_QUEUE, workflows=[QuestionAnswerWorkflow], activities=[fail_question_answer]
            ),
            Worker(env.client, task_queue=LLM_TASK_QUEUE, activities=[generate_question_answer]),
            get_test_client() as api,
        ):
            for transcription_id, question, expected in [
                (foreign, "When?", 404),
                (processing, "When?", 409),
                (own, "   ", 422),
            ]:
                response = await api.post(f"/transcriptions/{transcription_id}/questions", json={"question": question})
                assert response.status_code == expected
            assert not handles
            created = await api.post(f"/transcriptions/{own}/questions", json={"question": " When is delivery? "})
            assert created.status_code == 202
            question_id = created.json()["id"]
            if fails:
                with pytest.raises(WorkflowFailureError):
                    await handles[0].result()
            else:
                await handles[0].result()
            result = (await api.get(f"/transcriptions/{own}/questions/{question_id}")).json()
            assert result["status"] == ("failed" if fails else "completed")
            assert result["question"] == "When is delivery?"
            assert result["error"] == (service.ANSWER_FAILED if fails else None)
            if not fails:
                assert result["answer"] == "<ul>\n<li><strong>Delivery:</strong> Friday [0].</li>\n</ul>\n"
                assert "citations" not in result
                generated.assert_awaited_once_with(TRANSCRIPT, "When is delivery?")
                await api.patch(
                    f"/transcriptions/{own}", json={"dialogue_entries": [{**TRANSCRIPT[0], "text": "Changed"}]}
                )
                saved = (await api.get(f"/transcriptions/{own}/questions/{question_id}")).json()
                assert saved == result
                transcript = (await api.get(f"/transcriptions/{own}")).json()
                assert transcript["dialogue_entries"][0]["text"] == "Changed"
            assert (await api.get(f"/transcriptions/{foreign}/questions/{question_id}")).status_code == 404
            assert (await api.get(f"/transcriptions/{foreign}/questions")).status_code == 404
            assert (await api.get(f"/transcriptions/{processing}/questions/{question_id}")).status_code == 404
            assert (await api.get(f"/transcriptions/{own}/questions")).json()["items"] == [result]
            await api.delete(f"/transcriptions/{own}")
    async with AsyncSession(async_engine) as session:
        assert (
            await session.exec(select(QuestionAnswer).where(QuestionAnswer.id == uuid.UUID(question_id)))
        ).first() is None


@pytest.mark.asyncio(loop_scope="session")
async def test_missing_workflow_after_timeout_can_start_later(transcripts, monkeypatch):
    client = SimpleNamespace(
        start_workflow=AsyncMock(side_effect=RPCError("Start timed out", RPCStatusCode.DEADLINE_EXCEEDED, b"")),
        get_workflow_handle=Mock(
            return_value=SimpleNamespace(
                describe=AsyncMock(side_effect=RPCError("Not created yet", RPCStatusCode.NOT_FOUND, b""))
            )
        ),
    )
    monkeypatch.setattr("backend.utils.temporal.get_temporal_client", AsyncMock(return_value=client))
    monkeypatch.setattr(
        service,
        "generate_answer",
        AsyncMock(return_value="Friday [0]."),
    )
    async with get_test_client() as api:
        url = f"/transcriptions/{transcripts[0]}/questions"
        response = await api.post(url, json={"question": "When?"})
        assert response.status_code == 202
        queued = response.json()
        assert queued["status"] == "awaiting_start"
        assert queued["error"] is None

        await ActivityEnvironment().run(generate_question_answer, queued["id"])

        saved = (await api.get(f"{url}/{queued['id']}")).json()
        assert saved["status"] == "completed"
        assert saved["answer"] == "<p>Friday [0].</p>\n"
        assert saved["error"] is None
    client.start_workflow.assert_awaited_once()


@pytest.mark.asyncio(loop_scope="session")
async def test_enqueue_failure_does_not_leave_an_unfinished_answer(transcripts, monkeypatch):
    own = transcripts[0]
    monkeypatch.setattr(
        "backend.api.routes.questions.temporal.start_question_answer_workflow",
        AsyncMock(side_effect=ConnectionError("Temporal unavailable")),
    )
    async with get_test_client() as api:
        response = await api.post(f"/transcriptions/{own}/questions", json={"question": "When?"})
        assert response.status_code == 503
        saved = (await api.get(f"/transcriptions/{own}/questions")).json()["items"]
        assert len(saved) == 1
        assert saved[0]["status"] == "failed"


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("status", [JobStatus.IN_PROGRESS, JobStatus.COMPLETED])
async def test_enqueue_error_cannot_overwrite_worker_progress(transcripts, monkeypatch, status):
    async def start(question_id, **_metadata):
        async with AsyncSession(async_engine) as session:
            await session.exec(
                update(QuestionAnswer)
                .where(QuestionAnswer.id == question_id)
                .values(status=status, answer="Saved answer [0].")
            )
            await session.commit()
        msg = "Start response lost"
        raise ConnectionError(msg)

    monkeypatch.setattr("backend.api.routes.questions.temporal.start_question_answer_workflow", start)
    async with get_test_client() as api:
        response = await api.post(f"/transcriptions/{transcripts[0]}/questions", json={"question": "When?"})
    assert response.status_code == 202
    assert response.json()["status"] == status
    assert response.json()["answer"] == "Saved answer [0]."
    assert response.json()["error"] is None


@pytest.mark.asyncio(loop_scope="session")
async def test_question_history_is_bounded_and_ordered(transcripts):
    now = datetime.now(UTC)
    async with AsyncSession(async_engine) as session:
        for index in range(23):
            session.add(
                QuestionAnswer(
                    transcription_id=transcripts[0],
                    question=str(index),
                    created_datetime=now + timedelta(seconds=index),
                )
            )
        await session.commit()
    async with get_test_client() as api:
        url = f"/transcriptions/{transcripts[0]}/questions"
        response = await api.get(url)
        assert response.headers["Cache-Control"] == "private, no-store"
        first = response.json()
        assert len(first["items"]) == 20
        assert first["total_count"] == 23
        assert first["total_pages"] == 2
        second = (await api.get(url, params={"page": 2})).json()
        assert [item["question"] for item in first["items"] + second["items"]] == [
            str(index) for index in reversed(range(23))
        ]
        assert (await api.get(url, params={"page": 3})).json()["items"] == []
        assert (await api.get(url, params={"page": 0})).status_code == 422
        assert (await api.get(url, params={"page_size": 51})).status_code == 422


@pytest.mark.asyncio(loop_scope="session")
async def test_cleanup_recovers_unenqueued_questions_without_touching_terminal_results(transcripts, monkeypatch):
    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        monkeypatch.setattr(
            cleanup, "AsyncSession", lambda _: AsyncSession(connection, join_transaction_mode="create_savepoint")
        )
        try:
            rows = [
                QuestionAnswer(
                    transcription_id=transcripts[0],
                    question="When?",
                    status=status,
                    answer="Saved answer",
                    created_datetime=datetime.now(UTC) - timedelta(days=age),
                )
                for age in (0, 2)
                for status in JobStatus
            ]
            async with AsyncSession(connection, expire_on_commit=False) as session:
                session.add_all(rows)
                await session.commit()
            await ActivityEnvironment().run(cleanup.cleanup_failed_records)
            async with AsyncSession(connection) as session:
                for index, original in enumerate(rows):
                    saved = await session.get(QuestionAnswer, original.id)
                    unfinished = original.status in (JobStatus.AWAITING_START, JobStatus.IN_PROGRESS)
                    expected = JobStatus.FAILED if index >= len(JobStatus) and unfinished else original.status
                    assert saved.status == expected
                    assert saved.answer == "Saved answer"
        finally:
            await transaction.rollback()


@pytest.mark.asyncio
@pytest.mark.parametrize("transient", [False, True])
async def test_activity_failure_does_not_serialize_private_evidence(monkeypatch, transient):
    error = (
        OperationalError("UPDATE answers", {"answer": "PRIVATE ANSWER", "question": "PRIVATE QUESTION"}, Exception())
        if transient
        else ValueError("PRIVATE QUESTION")
    )
    monkeypatch.setattr(service, "process_question_answer", AsyncMock(side_effect=error))
    with pytest.raises(ApplicationError) as caught:
        await ActivityEnvironment().run(generate_question_answer, str(uuid.uuid4()))
    failure = Failure()
    DefaultFailureConverter().to_failure(caught.value, PayloadConverter.default, failure)
    assert failure.message == service.ANSWER_FAILED
    assert failure.application_failure_info.non_retryable is not transient
    assert not failure.HasField("cause")
    assert "PRIVATE" not in str(failure)
