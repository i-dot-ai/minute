import pytest
from sqlmodel import col, delete
from sqlmodel.ext.asyncio.session import AsyncSession

from common.auth import get_user_info
from common.database.postgres_database import async_engine
from common.database.postgres_models import JobStatus, Transcription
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
@pytest.mark.parametrize("keywords", [None, [], ["procurement"]])
async def test_transcription_responses_include_read_only_keywords(keywords):
    entry = {"text": "Discussion of supplier selection", "speaker": "A", "start_time": 0, "end_time": 1}
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        owner = await get_or_create_user(session, get_user_info(None).email.lower())
        transcription = Transcription(
            user_id=owner.id,
            status=JobStatus.COMPLETED,
            dialogue_entries=[entry],
            search_keywords=keywords,
        )
        session.add(transcription)
        await session.commit()

    try:
        path = f"/transcriptions/{transcription.id}"
        async with get_test_client() as client:
            response = await client.get(path)
            assert response.status_code == 200
            assert response.json()["search_keywords"] == keywords
            response = await client.patch(
                path,
                json={
                    "title": "Renamed meeting",
                    "dialogue_entries": [{**entry, "text": "Something else"}],
                    "search_keywords": ["manual keyword"],
                },
            )
            assert response.status_code == 200
            assert response.json()["search_keywords"] == keywords
            assert (await client.get(path)).json()["search_keywords"] == keywords

        async with AsyncSession(async_engine) as session:
            stored = await session.get(Transcription, transcription.id)
            assert stored.dialogue_entries[0]["text"] == "Something else"
            assert stored.search_keywords == keywords
    finally:
        async with AsyncSession(async_engine) as session:
            await session.exec(delete(Transcription).where(col(Transcription.id) == transcription.id))
            await session.commit()
