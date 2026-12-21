"""API credentials use the same users/permissions, but never the local dummy fallback."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from sqlmodel import delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from common.database.postgres_database import async_engine
from common.database.postgres_models import ApiToken, Recording, Transcription, User
from tests.utils import get_test_client


@pytest_asyncio.fixture
async def token_users(monkeypatch):
    owner = User(email=f"api-owner-{uuid4().hex}@example.gov.uk")
    other = User(email=f"api-other-{uuid4().hex}@example.gov.uk")
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        session.add_all([owner, other])
        await session.commit()
    monkeypatch.setattr(
        "backend.api.dependencies.get_current_user.get_user_info",
        lambda _: SimpleNamespace(email=owner.email, is_authorised=True),
    )
    yield owner, other
    async with AsyncSession(async_engine) as session:
        for user in (owner, other):
            await session.exec(delete(Recording).where(Recording.user_id == user.id))
            await session.exec(delete(Transcription).where(Transcription.user_id == user.id))
            await session.delete(await session.get(User, user.id))
        await session.commit()


@pytest.mark.asyncio(loop_scope="session")
async def test_token_lifecycle_stores_only_digest(token_users):
    owner, _ = token_users
    async with get_test_client() as client:
        created = await client.post("/users/me/api-tokens", json={"name": "  Local script  "})
        assert created.status_code == 201
        assert created.headers["cache-control"] == "no-store"
        data = created.json()
        token = data["token"]
        assert token.startswith("minute_")
        assert data["name"] == "Local script"
        assert datetime.fromisoformat(data["expires_at"]) > datetime.now(UTC) + timedelta(days=29)

        async with AsyncSession(async_engine) as session:
            row = await session.get(ApiToken, UUID(data["id"]))
            assert row.user_id == owner.id
            assert row.token_digest == hashlib.sha256(token.encode()).hexdigest()
            assert "token_digest" not in row.model_dump()
            assert token not in str(row.model_dump())

        listed = await client.get("/users/me/api-tokens")
        assert listed.headers["cache-control"] == "no-store"
        assert len(listed.json()) == 1
        assert "token" not in listed.json()[0]
        assert "token_digest" not in listed.json()[0]

        headers = {"Authorization": f"Bearer {token}"}
        me = await client.get("/api/external/users/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["id"] == str(owner.id)

        revoked = await client.delete(f"/users/me/api-tokens/{data['id']}")
        assert revoked.status_code == 204
        assert (await client.get("/api/external/users/me", headers=headers)).status_code == 401
        assert (await client.get("/users/me/api-tokens")).json() == []


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.usefixtures("token_users")
@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
async def test_token_name_validation(name):
    async with get_test_client() as client:
        assert (await client.post("/users/me/api-tokens", json={"name": name})).status_code == 422


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.usefixtures("token_users")
@pytest.mark.parametrize("authorization", [None, "Basic abc", "Bearer", "Bearer invalid", "Bearer minute_" + "a" * 43])
async def test_external_api_rejects_missing_and_invalid_credentials_even_locally(authorization):
    headers = {"x-amzn-oidc-data": "must-not-be-used"}
    if authorization is not None:
        headers["Authorization"] = authorization
    async with get_test_client() as client:
        response = await client.get("/api/external/users/me", headers=headers)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert (await client.get("/users/me")).status_code == 200
        if authorization is not None:
            # Also reject invalid bearer auth on the original routes, rather than falling back to SSO/local.
            assert (await client.get("/users/me", headers=headers)).status_code == 401


@pytest.mark.asyncio(loop_scope="session")
async def test_expired_token_is_rejected(token_users):
    owner, _ = token_users
    token = f"minute_{secrets.token_urlsafe(32)}"
    async with AsyncSession(async_engine) as session:
        session.add(
            ApiToken(
                user_id=owner.id,
                name="Expired",
                token_digest=hashlib.sha256(token.encode()).hexdigest(),
                expires_at=datetime.now(UTC) - timedelta(seconds=1),
            )
        )
        await session.commit()
    async with get_test_client() as client:
        response = await client.get("/api/external/users/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401


@pytest.mark.asyncio(loop_scope="session")
async def test_tokens_cannot_manage_credentials_and_are_user_scoped(token_users):
    owner, other = token_users
    other_secret = f"minute_{secrets.token_urlsafe(32)}"
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        other_token = ApiToken(
            user_id=other.id,
            name="Other user's token",
            token_digest=hashlib.sha256(other_secret.encode()).hexdigest(),
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        session.add(other_token)
        await session.commit()

    headers = {"Authorization": f"Bearer {other_secret}", "x-amzn-oidc-data": "ignored"}
    async with get_test_client() as client:
        assert (await client.get("/api/external/users/me", headers=headers)).json()["id"] == str(other.id)
        assert (await client.get("/users/me")).json()["id"] == str(owner.id)
        assert (await client.get("/users/me/api-tokens")).json() == []
        assert (await client.delete(f"/users/me/api-tokens/{other_token.id}")).status_code == 404
        for prefix in ("", "/api/external"):
            assert (await client.get(f"{prefix}/users/me/api-tokens", headers=headers)).status_code == 403
            assert (
                await client.post(f"{prefix}/users/me/api-tokens", headers=headers, json={"name": "Replacement"})
            ).status_code == 403
            assert (
                await client.delete(f"{prefix}/users/me/api-tokens/{other_token.id}", headers=headers)
            ).status_code == 403


@pytest.mark.asyncio(loop_scope="session")
async def test_existing_resource_permissions_apply_to_api_tokens(token_users):
    owner, other = token_users
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        own = Transcription(user_id=owner.id, title="Shared with browser")
        private = Transcription(user_id=other.id, title="Not shared")
        session.add_all([own, private])
        await session.commit()
    async with get_test_client() as client:
        token = (await client.post("/users/me/api-tokens", json={"name": "Script"})).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert (await client.get(f"/api/external/transcriptions/{private.id}", headers=headers)).status_code == 404
        assert (await client.delete(f"/api/external/transcriptions/{private.id}", headers=headers)).status_code == 404
        assert (await client.get(f"/api/external/transcriptions/{own.id}", headers=headers)).json()[
            "title"
        ] == own.title
        assert (await client.get(f"/transcriptions/{own.id}")).json()["title"] == own.title


@pytest.mark.asyncio(loop_scope="session")
async def test_api_tokens_preserve_department_retention(token_users):
    owner, _ = token_users
    async with get_test_client() as client:
        token = (await client.post("/users/me/api-tokens", json={"name": "Department script"})).json()["token"]
        async with AsyncSession(async_engine) as session:
            user = await session.get(User, owner.id)
            user.email = f"api-retention-{uuid4().hex}@businessandtrade.gov.uk"
            user.data_retention_days = None
            await session.commit()
        response = await client.get("/api/external/users/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        assert response.json()["data_retention_days"] == 30


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.usefixtures("token_users")
async def test_headless_upload_goes_directly_to_ministack_s3(monkeypatch):
    from backend.api.routes import recordings
    from backend.api.routes.transcriptions import router as transcription_router
    from common.services.storage_services import s3

    monkeypatch.setattr(s3.settings, "ENVIRONMENT", "local")
    monkeypatch.setattr(s3.settings, "USE_MINISTACK", True)
    monkeypatch.setattr(s3.settings, "MINISTACK_URL", "http://localhost:4566")
    monkeypatch.setattr(s3.settings, "MINISTACK_PUBLIC_URL", "http://localhost:4566")
    monkeypatch.setattr(recordings, "storage_service", s3.S3StorageService)
    monkeypatch.setattr(transcription_router, "storage_service", s3.S3StorageService)
    start = AsyncMock()
    monkeypatch.setattr(transcription_router.temporal, "start_transcription_workflow", start)
    recording_id = None
    try:
        async with get_test_client() as client:
            token = (await client.post("/users/me/api-tokens", json={"name": "Upload script"})).json()["token"]
            headers = {"Authorization": f"Bearer {token}"}
            created = await client.post("/api/external/recordings", headers=headers, json={"file_extension": "mp3"})
            assert created.status_code == 200
            recording_id = UUID(created.json()["id"])
            upload_url = created.json()["upload_url"]
            assert upload_url.startswith("http://localhost:4566/")
            payload = {"recording_id": str(recording_id), "template_name": "General"}
            assert (await client.post("/api/external/transcriptions", headers=headers, json=payload)).status_code == 404

            # No Minute auth header on the independent storage request.
            async with httpx.AsyncClient() as storage:
                uploaded = await storage.put(upload_url, content=b"test recording bytes")
                assert uploaded.is_success
            async with AsyncSession(async_engine) as session:
                recording = await session.get(Recording, recording_id)
                assert await s3.S3StorageService.get_object_size(recording.s3_file_key) == len(b"test recording bytes")
            response = await client.post("/api/external/transcriptions", headers=headers, json=payload)
            assert response.status_code == 201
            start.assert_awaited_once()
            assert (await client.post("/api/external/transcriptions", headers=headers, json=payload)).status_code == 409
    finally:
        if recording_id is not None:
            async with AsyncSession(async_engine) as session:
                recording = (await session.exec(select(Recording).where(Recording.id == recording_id))).one()
                await s3.S3StorageService.delete(recording.s3_file_key)
