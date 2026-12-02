"""DB-backed tests for the audit log model, writer and read endpoints.

Requires the docker-compose Postgres (`make run`).
"""

import uuid

import pytest
import pytest_asyncio
from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from common.audit import AuditEventType, record_audit_event
from common.auth import get_user_info
from common.authz import AccessBasis, RoleName
from common.database.postgres_database import async_engine
from common.database.postgres_models import (
    AuditLog,
    Membership,
    Minute,
    Organisation,
    ResourceType,
    Transcription,
    User,
)
from tests.utils import get_or_create_user, get_test_client

OTHER_OWNER_EMAIL = "audit-other-owner@example.com"


@pytest_asyncio.fixture
async def audit_fixture():
    """Caller is a file admin in an org.

    - ``org_transcription`` is owned by a *different* user in that org.
    - ``own_transcription`` is the caller's personal content (no org).

    Audit rows are seeded directly by the tests that need them.
    """
    data: dict[str, uuid.UUID] = {}
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        caller = await get_or_create_user(session, get_user_info(None).email.lower())
        other = await get_or_create_user(session, OTHER_OWNER_EMAIL)

        org = Organisation(name="Audit Org")
        session.add(org)
        await session.flush()

        caller_membership = Membership(
            user_id=caller.id, org_id=org.id, is_active=True, roles=[RoleName.MEMBER, RoleName.FILE_ADMIN]
        )
        other_membership = Membership(user_id=other.id, org_id=org.id, is_active=True, roles=[RoleName.MEMBER])
        session.add_all([caller_membership, other_membership])

        org_transcription = Transcription(user_id=other.id, org_id=org.id, title="Someone else's meeting")
        own_transcription = Transcription(user_id=caller.id, org_id=None, title="My meeting")
        session.add_all([org_transcription, own_transcription])
        await session.flush()

        own_minute = Minute(transcription_id=own_transcription.id, template_name="General")
        session.add(own_minute)
        await session.commit()

        data = {
            "org": org.id,
            "org_transcription": org_transcription.id,
            "own_transcription": own_transcription.id,
            "own_minute": own_minute.id,
            "caller": caller.id,
            "other": other.id,
        }

    yield data

    async with AsyncSession(async_engine) as session:
        tx_ids = [data["org_transcription"], data["own_transcription"]]
        resource_ids = [*tx_ids, data["own_minute"]]
        await session.exec(delete(AuditLog).where(col(AuditLog.resource_id).in_(resource_ids)))
        await session.exec(delete(Transcription).where(col(Transcription.id).in_(tx_ids)))
        await session.exec(delete(Membership).where(Membership.org_id == data["org"]))
        await session.exec(delete(Organisation).where(Organisation.id == data["org"]))
        await session.commit()


async def _seed_event(
    *,
    actor_id: uuid.UUID,
    actor_email: str,
    resource_id: uuid.UUID,
    access_basis: AccessBasis,
    org_id: uuid.UUID | None = None,
    subject_user_id: uuid.UUID | None = None,
    reason: str | None = None,
) -> None:
    """Seed a single VIEW audit row directly through the writer."""
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        actor = await session.get(User, actor_id)
        assert actor is not None
        assert actor.email == actor_email
        await record_audit_event(
            session,
            actor=actor,
            event_type=AuditEventType.VIEW,
            access_basis=access_basis,
            org_id=org_id,
            resource_type=ResourceType.TRANSCRIPTION,
            resource_id=resource_id,
            subject_user_id=subject_user_id,
            metadata={"reason": reason} if reason else None,
        )


@pytest.mark.asyncio(loop_scope="session")
async def test_audit_log_read_returns_entries_for_file_admin(audit_fixture):
    await _seed_event(
        actor_id=audit_fixture["caller"],
        actor_email=get_user_info(None).email.lower(),
        resource_id=audit_fixture["org_transcription"],
        access_basis=AccessBasis.ANY,
        org_id=audit_fixture["org"],
        subject_user_id=audit_fixture["other"],
        reason="Routine check",
    )

    async with get_test_client() as ac:
        resp = await ac.get(f"/transcriptions/{audit_fixture['org_transcription']}/audit-log")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total_count"] == 1
    entry = body["items"][0]
    assert entry["event_type"] == AuditEventType.VIEW
    assert entry["resource_type"] == ResourceType.TRANSCRIPTION
    assert entry["access_basis"] == AccessBasis.ANY
    assert entry["reason"] == "Routine check"
    assert entry["actor_user_id"] == str(audit_fixture["caller"])


@pytest.mark.asyncio(loop_scope="session")
async def test_audit_log_read_is_not_itself_audited(audit_fixture):
    async with get_test_client() as ac:
        await ac.get(f"/transcriptions/{audit_fixture['own_transcription']}/audit-log")
    # Reading the (empty) audit log must not create a row.
    async with AsyncSession(async_engine) as session:
        rows = (
            await session.exec(select(AuditLog).where(AuditLog.resource_id == audit_fixture["own_transcription"]))
        ).all()
    assert list(rows) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_audit_log_read_404_for_unknown_transcription():
    async with get_test_client() as ac:
        resp = await ac.get(f"/transcriptions/{uuid.uuid4()}/audit-log")
    assert resp.status_code == 404


@pytest.mark.asyncio(loop_scope="session")
async def test_member_without_audit_any_cannot_read_others_audit_log(audit_fixture):
    """A caller holding only auditlog.view.own (plain member) is denied the
    audit log for someone else's content — proving the gate is the dedicated
    audit permission, not file.read."""
    caller_email = get_user_info(None).email.lower()
    async with AsyncSession(async_engine) as session:
        caller = (await session.exec(select(User).where(User.email == caller_email))).one()
        membership = (
            await session.exec(
                select(Membership).where(Membership.user_id == caller.id, Membership.org_id == audit_fixture["org"])
            )
        ).one()
        membership.roles = [RoleName.MEMBER]
        session.add(membership)
        await session.commit()

    async with get_test_client() as ac:
        resp = await ac.get(f"/transcriptions/{audit_fixture['org_transcription']}/audit-log")
    assert resp.status_code == 404


@pytest.mark.asyncio(loop_scope="session")
async def test_org_audit_log_lists_all_org_events_for_file_admin(audit_fixture):
    """The org-scoped view returns events across the org, not just one file."""
    await _seed_event(
        actor_id=audit_fixture["caller"],
        actor_email=get_user_info(None).email.lower(),
        resource_id=audit_fixture["org_transcription"],
        access_basis=AccessBasis.ANY,
        org_id=audit_fixture["org"],
        subject_user_id=audit_fixture["other"],
        reason="Routine check",
    )

    async with get_test_client() as ac:
        resp = await ac.get(f"/organisations/{audit_fixture['org']}/audit-log")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total_count"] >= 1
    resource_ids = {item["resource_id"] for item in body["items"]}
    assert str(audit_fixture["org_transcription"]) in resource_ids


@pytest.mark.asyncio(loop_scope="session")
async def test_org_audit_log_denied_without_audit_any(audit_fixture):
    """A plain member (no auditlog.view.any) cannot read the org audit log."""
    caller_email = get_user_info(None).email.lower()
    async with AsyncSession(async_engine) as session:
        caller = (await session.exec(select(User).where(User.email == caller_email))).one()
        membership = (
            await session.exec(
                select(Membership).where(Membership.user_id == caller.id, Membership.org_id == audit_fixture["org"])
            )
        ).one()
        membership.roles = [RoleName.MEMBER]
        session.add(membership)
        await session.commit()

    async with get_test_client() as ac:
        resp = await ac.get(f"/organisations/{audit_fixture['org']}/audit-log")
    assert resp.status_code == 404


@pytest.mark.asyncio(loop_scope="session")
async def test_org_audit_log_includes_moved_content_with_stale_org_id(audit_fixture):
    """Content moved into an org surfaces in the org view even if the row's
    ``org_id`` predates the move (we never rewrite historical rows)."""
    moved_tx_id = uuid.uuid4()
    caller_email = get_user_info(None).email.lower()
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        caller = (await session.exec(select(User).where(User.email == caller_email))).one()
        # A transcription now owned by the org...
        moved = Transcription(id=moved_tx_id, user_id=caller.id, org_id=audit_fixture["org"], title="Moved in")
        session.add(moved)
        await session.flush()
        # ...but whose audit row was written while it was still personal (org_id=None).
        await record_audit_event(
            session,
            actor=caller,
            event_type=AuditEventType.VIEW,
            access_basis=AccessBasis.OWN,
            org_id=None,
            resource_type=ResourceType.TRANSCRIPTION,
            resource_id=moved_tx_id,
            subject_user_id=caller.id,
        )

    try:
        async with get_test_client() as ac:
            resp = await ac.get(f"/organisations/{audit_fixture['org']}/audit-log")
        assert resp.status_code == 200
        resource_ids = {item["resource_id"] for item in resp.json()["items"]}
        assert str(moved_tx_id) in resource_ids
    finally:
        async with AsyncSession(async_engine) as session:
            await session.exec(delete(AuditLog).where(AuditLog.resource_id == moved_tx_id))
            await session.exec(delete(Transcription).where(Transcription.id == moved_tx_id))
            await session.commit()


class _BoomSession:
    """A session wrapper whose ``commit`` always fails, to exercise the
    best-effort vs blocking paths of ``record_audit_event``."""

    def __init__(self, real):
        self._real = real

    def add(self, obj):
        self._real.add(obj)

    async def exec(self, *a, **k):
        return await self._real.exec(*a, **k)

    async def commit(self):
        error = RuntimeError("boom")
        raise error

    async def rollback(self):
        await self._real.rollback()

    async def refresh(self, obj):
        await self._real.refresh(obj)


@pytest.mark.asyncio(loop_scope="session")
async def test_best_effort_write_failure_does_not_raise():
    """A non-blocking write that fails to commit is swallowed (returns None)."""
    caller_email = get_user_info(None).email.lower()
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        caller = (await session.exec(select(User).where(User.email == caller_email))).one()

    async with AsyncSession(async_engine) as real:
        result = await record_audit_event(
            _BoomSession(real),  # type: ignore[arg-type]
            actor=caller,
            event_type=AuditEventType.EXPORT,
            access_basis=AccessBasis.OWN,
            blocking=False,
        )
    assert result is None


@pytest.mark.asyncio(loop_scope="session")
async def test_blocking_write_failure_raises():
    """A blocking write that fails to commit propagates the error."""
    caller_email = get_user_info(None).email.lower()
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        caller = (await session.exec(select(User).where(User.email == caller_email))).one()

    async with AsyncSession(async_engine) as real:
        with pytest.raises(RuntimeError, match="boom"):
            await record_audit_event(
                _BoomSession(real),  # type: ignore[arg-type]
                actor=caller,
                event_type=AuditEventType.EXPORT,
                access_basis=AccessBasis.ANY,
                blocking=True,
            )
