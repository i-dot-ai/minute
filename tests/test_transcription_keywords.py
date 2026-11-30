import uuid

import pytest
from sqlmodel import col, delete
from sqlmodel.ext.asyncio.session import AsyncSession

from common.auth import get_user_info
from common.database.postgres_database import async_engine
from common.database.postgres_models import JobStatus, Transcription, User
from common.generate_meeting_title import MeetingTitleResponse
from tests.utils import get_or_create_user, get_test_client


def test_generated_keywords_are_normalized_and_validated():
    metadata = MeetingTitleResponse(
        title="Procurement review",
        keywords=[
            " Freedom  of information ",
            "FREEDOM OF INFORMATION",
            " ",
            "word\x00word",
            "first\nsecond",
            "x" * 101,
        ],
    )
    assert metadata.keywords == ["Freedom of information"]


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("keywords", [["procurement", "Freedom of information"], [], None])
async def test_get_transcription_keywords(keywords):
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        owner = await get_or_create_user(session, get_user_info(None).email.lower())
        transcription = Transcription(user_id=owner.id, search_keywords=keywords)
        session.add(transcription)
        await session.commit()

    try:
        async with get_test_client() as client:
            response = await client.get(f"/transcriptions/{transcription.id}/keywords")
        assert response.status_code == 200
        assert response.json() == (keywords or [])
        assert response.headers["Cache-Control"] == "no-store"
    finally:
        async with AsyncSession(async_engine) as session:
            await session.exec(delete(Transcription).where(col(Transcription.id) == transcription.id))
            await session.commit()


@pytest.mark.asyncio(loop_scope="session")
async def test_keywords_are_not_accessible_for_other_users_or_missing_transcriptions():
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        other_user = User(email=f"keywords-{uuid.uuid4()}@example.com")
        session.add(other_user)
        await session.flush()
        transcription = Transcription(user_id=other_user.id, search_keywords=["private"])
        session.add(transcription)
        await session.commit()

    try:
        async with get_test_client() as client:
            for transcription_id in (transcription.id, uuid.uuid4()):
                response = await client.get(f"/transcriptions/{transcription_id}/keywords")
                assert response.status_code == 404
                assert response.json() == {"detail": "Transcription not found"}
    finally:
        async with AsyncSession(async_engine) as session:
            await session.exec(delete(Transcription).where(col(Transcription.id) == transcription.id))
            await session.exec(delete(User).where(col(User.id) == other_user.id))
            await session.commit()


@pytest.mark.asyncio(loop_scope="session")
async def test_transcript_edits_preserve_keywords_without_exposing_them():
    entry = {"text": "Discussion of supplier selection", "speaker": "A", "start_time": 0, "end_time": 1}
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        owner = await get_or_create_user(session, get_user_info(None).email.lower())
        transcription = Transcription(
            user_id=owner.id,
            status=JobStatus.COMPLETED,
            dialogue_entries=[entry],
            search_keywords=["procurement"],
        )
        session.add(transcription)
        await session.commit()

    try:
        path = f"/transcriptions/{transcription.id}"
        async with get_test_client() as client:
            response = await client.patch(
                path,
                json={
                    "title": "Renamed meeting",
                    "dialogue_entries": [{**entry, "text": "Something else"}],
                    "search_keywords": ["manual keyword"],
                },
            )
            assert response.status_code == 200
            assert "search_keywords" not in response.json()
            assert "search_keywords" not in (await client.get(path)).json()

        async with AsyncSession(async_engine) as session:
            stored = await session.get(Transcription, transcription.id)
            assert stored.dialogue_entries[0]["text"] == "Something else"
            assert stored.search_keywords == ["procurement"]
    finally:
        async with AsyncSession(async_engine) as session:
            await session.exec(delete(Transcription).where(col(Transcription.id) == transcription.id))
            await session.commit()
