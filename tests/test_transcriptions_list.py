"""Tests for the paginated GET /transcriptions endpoint.

Rows belong to an isolated test user, so pagination and retention checks do not
depend on search results or existing meetings in the development database.

Requires the docker-compose Postgres (`make run`).
"""

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlmodel import col, delete
from sqlmodel.ext.asyncio.session import AsyncSession

from common.database.postgres_database import async_engine
from common.database.postgres_models import JobStatus, Transcription, User
from tests.utils import get_test_client

# Recent enough that the rows never fall the wrong side of the retention cutoff.
SEED_TIME = datetime.now(UTC) - timedelta(minutes=10)


@pytest_asyncio.fixture
async def list_user(monkeypatch):
    email = f"listtest{uuid.uuid4().hex}@example.com"
    monkeypatch.setattr(
        "backend.api.dependencies.get_current_user.get_user_info",
        lambda _token: SimpleNamespace(email=email, is_authorised=True),
    )
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        user = User(email=email)
        session.add(user)
        await session.commit()
    yield user.id
    async with AsyncSession(async_engine) as session:
        await session.exec(delete(User).where(User.id == user.id))
        await session.commit()


async def _seed(user_id: uuid.UUID, rows: list[tuple[JobStatus, datetime]]) -> list[uuid.UUID]:
    ids: list[uuid.UUID] = []
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        for index, (status, created) in enumerate(rows):
            transcription = Transcription(
                user_id=user_id,
                title=f"meeting {index}",
                status=status,
                created_datetime=created,
                dialogue_entries=[{"speaker": "A", "text": f"body {index}", "start_time": 0.0, "end_time": 1.0}],
            )
            session.add(transcription)
            ids.append(transcription.id)
        await session.commit()
    return ids


async def _delete(ids: list[uuid.UUID]) -> None:
    async with AsyncSession(async_engine) as session:
        await session.exec(delete(Transcription).where(col(Transcription.id).in_(ids)))
        await session.commit()


@pytest_asyncio.fixture
async def seeded(list_user):
    """Three transcriptions belonging to the isolated user; yields their IDs."""
    # Spaced timestamps so the newest-first ordering is assertable.
    ids = await _seed(
        list_user,
        [
            (JobStatus.COMPLETED, SEED_TIME),
            (JobStatus.COMPLETED, SEED_TIME + timedelta(minutes=1)),
            (JobStatus.FAILED, SEED_TIME + timedelta(minutes=2)),
        ],
    )
    yield ids
    await _delete(ids)


@pytest_asyncio.fixture
async def seeded_old(list_user):
    """A single transcription old enough to sit beyond any retention cutoff."""
    ids = await _seed(list_user, [(JobStatus.COMPLETED, datetime(2024, 1, 1, 12, 0, tzinfo=UTC))])
    yield ids
    await _delete(ids)


@pytest.mark.asyncio(loop_scope="session")
async def test_list_transcriptions_paginates(seeded):
    ids = seeded
    async with get_test_client() as ac:
        first = await ac.get("/transcriptions", params={"page_size": 2})
        assert first.status_code == 200
        body = first.json()
        assert body["total_count"] == 3
        assert body["total_pages"] == 2
        assert body["page"] == 1
        assert body["page_size"] == 2
        # Newest first: index 2 was created last.
        assert [item["title"] for item in body["items"]] == ["meeting 2", "meeting 1"]

        second = await ac.get("/transcriptions", params={"page_size": 2, "page": 2})
        assert second.status_code == 200
        body = second.json()
        assert body["total_count"] == 3
        assert body["page"] == 2
        assert [item["title"] for item in body["items"]] == ["meeting 0"]
        assert {uuid.UUID(item["id"]) for item in body["items"]} <= set(ids)


@pytest.mark.asyncio(loop_scope="session")
async def test_list_transcriptions_metadata_and_failed_filter(seeded):  # noqa: ARG001 # Seeds the user's meetings.
    async with get_test_client() as ac:
        response = await ac.get("/transcriptions", params={"page_size": 1})
        item = response.json()["items"][0]
        assert item["text"] == "body 2"
        assert item["status"] == JobStatus.FAILED
        assert item["expiring"] is False

        filtered = await ac.get("/transcriptions", params={"filter_by": "failed"})
        body = filtered.json()
        assert body["total_count"] == 1
        assert body["items"][0]["status"] == JobStatus.FAILED


@pytest.mark.asyncio(loop_scope="session")
async def test_list_transcriptions_marks_old_rows_expiring(seeded_old):  # noqa: ARG001 # Seeds an old meeting.
    """A row older than the retention cutoff is flagged, and the expiring-soon filter finds it."""
    async with get_test_client() as ac:
        original = (await ac.get("/users/me")).json()["data_retention_days"]
        await ac.patch("/users/data-retention", json={"data_retention_days": 30})
        try:
            response = await ac.get("/transcriptions", params={"filter_by": "expiring-soon"})
            body = response.json()
            assert body["total_count"] == 1
            assert body["items"][0]["expiring"] is True
        finally:
            await ac.patch("/users/data-retention", json={"data_retention_days": original})


@pytest.mark.asyncio(loop_scope="session")
async def test_list_transcriptions_empty_result(list_user):  # noqa: ARG001 # Isolates the empty list.
    """An empty list still reports one page."""
    async with get_test_client() as ac:
        response = await ac.get("/transcriptions")
        assert response.status_code == 200
        body = response.json()
        assert body["items"] == []
        assert body["total_count"] == 0
        assert body["total_pages"] == 1
