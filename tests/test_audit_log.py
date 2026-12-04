"""DB-backed tests for the audit log: view logging, read endpoints and the writer.

Viewing content (a transcription, recording, minute or minute version) records a
VIEW audit row with the actor's :class:`AccessBasis` (own vs any). Privileged
(any) access requires a reason, captured in the row's metadata; without one the
request is rejected with a 403 and nothing is logged.

Requires the docker-compose Postgres (`make run`).
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlmodel import col, delete, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from common.audit import AUDIT_DEDUP_WINDOW, AuditEventType, record_audit_event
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

        await session.exec(
            delete(AuditLog).where(
                or_(
                    col(AuditLog.resource_owner_user_id).in_([caller.id, other.id]),
                    col(AuditLog.actor_user_id).in_([caller.id, other.id]),
                )
            )
        )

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

        user_ids = [data["caller"], data["other"]]
        await session.exec(
            delete(AuditLog).where(
                or_(
                    col(AuditLog.resource_id).in_(resource_ids),
                    col(AuditLog.resource_owner_user_id).in_(user_ids),
                    col(AuditLog.actor_user_id).in_(user_ids),
                )
            )
        )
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
    resource_owner_user_id: uuid.UUID | None = None,
    reason: str | None = None,
    transcription_id: uuid.UUID | None = None,
) -> None:
    """Seed a single VIEW audit row directly through the writer."""
    metadata: dict = {"transcription_id": str(transcription_id or resource_id)}
    if reason:
        metadata["reason"] = reason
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
            resource_owner_user_id=resource_owner_user_id,
            metadata=metadata,
        )


async def _audit_rows(transcription_id: uuid.UUID) -> list[AuditLog]:
    """Every audit row grouped under a transcription, via the metadata key the
    write path stamps - independent of whether the content still exists."""
    async with AsyncSession(async_engine) as session:
        return list(
            (
                await session.exec(
                    select(AuditLog).where(AuditLog.event_metadata["transcription_id"].astext == str(transcription_id))
                )
            ).all()
        )


@pytest.mark.asyncio(loop_scope="session")
async def test_owner_view_is_logged(audit_fixture):
    async with get_test_client() as ac:
        resp = await ac.get(f"/transcriptions/{audit_fixture['own_transcription']}")
    assert resp.status_code == 200

    rows = await _audit_rows(audit_fixture["own_transcription"])
    assert len(rows) == 1
    assert rows[0].event_type == AuditEventType.VIEW
    assert rows[0].resource_type == ResourceType.TRANSCRIPTION
    assert rows[0].event_metadata["access_basis"] == AccessBasis.OWN
    assert rows[0].event_metadata["actor_email"] == get_user_info(None).email.lower()


@pytest.mark.asyncio(loop_scope="session")
async def test_file_admin_view_without_reason_is_rejected_and_not_logged(audit_fixture):
    """Privileged (any) access requires a reason; without one it's a 403 and nothing is logged."""
    async with get_test_client() as ac:
        resp = await ac.get(f"/transcriptions/{audit_fixture['org_transcription']}")
    assert resp.status_code == 403
    assert resp.json()["detail"]["code"] == "access_reason_required"

    assert await _audit_rows(audit_fixture["org_transcription"]) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_file_admin_view_with_reason_is_allowed_and_logged(audit_fixture):
    async with get_test_client() as ac:
        resp = await ac.get(
            f"/transcriptions/{audit_fixture['org_transcription']}",
            headers={"X-Access-Reason": "Investigating a complaint"},
        )
        # A repeat within the window (different reason) must not add a row, and
        # the first reason is preserved.
        repeat = await ac.get(
            f"/transcriptions/{audit_fixture['org_transcription']}",
            headers={"X-Access-Reason": "A different reason"},
        )
    assert resp.status_code == 200
    assert repeat.status_code == 200

    rows = await _audit_rows(audit_fixture["org_transcription"])
    assert len(rows) == 1
    assert rows[0].event_metadata["access_basis"] == AccessBasis.ANY
    assert rows[0].event_metadata.get("reason") == "Investigating a complaint"


@pytest.mark.asyncio(loop_scope="session")
async def test_blank_reason_is_treated_as_missing(audit_fixture):
    async with get_test_client() as ac:
        resp = await ac.get(
            f"/transcriptions/{audit_fixture['org_transcription']}",
            headers={"X-Access-Reason": "   "},
        )
    assert resp.status_code == 403
    assert await _audit_rows(audit_fixture["org_transcription"]) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_repeat_views_in_window_collapse_to_one_row(audit_fixture):
    """The fan-out of a single sitting (many content GETs) must dedupe to one row."""
    async with get_test_client() as ac:
        for _ in range(4):
            resp = await ac.get(f"/transcriptions/{audit_fixture['own_transcription']}")
            assert resp.status_code == 200

    rows = await _audit_rows(audit_fixture["own_transcription"])
    assert len(rows) == 1


@pytest.mark.asyncio(loop_scope="session")
async def test_distinct_resource_types_are_not_deduped(audit_fixture):
    """Viewing the transcription and a minute are separate accesses -> two rows."""
    async with get_test_client() as ac:
        await ac.get(f"/transcriptions/{audit_fixture['own_transcription']}")
        await ac.get(f"/minutes/{audit_fixture['own_minute']}")

    rows = await _audit_rows(audit_fixture["own_transcription"])
    resource_types = {r.resource_type for r in rows}
    assert resource_types == {ResourceType.TRANSCRIPTION, ResourceType.MINUTE}


@pytest.mark.asyncio(loop_scope="session")
async def test_view_after_window_creates_new_row(audit_fixture):
    """A genuine re-visit after the dedup window creates a fresh row."""
    async with get_test_client() as ac:
        await ac.get(f"/transcriptions/{audit_fixture['own_transcription']}")

    # Backdate the first row to just outside the window so the next view doesn't dedupe.
    async with AsyncSession(async_engine) as session:
        row = (
            await session.exec(select(AuditLog).where(AuditLog.resource_id == audit_fixture["own_transcription"]))
        ).one()
        row.created_datetime = datetime.now(UTC) - AUDIT_DEDUP_WINDOW - timedelta(minutes=1)
        session.add(row)
        await session.commit()

    async with get_test_client() as ac:
        await ac.get(f"/transcriptions/{audit_fixture['own_transcription']}")

    rows = await _audit_rows(audit_fixture["own_transcription"])
    assert len(rows) == 2


@pytest.mark.asyncio(loop_scope="session")
async def test_minute_view_records_minute_resource_type(audit_fixture):
    async with get_test_client() as ac:
        resp = await ac.get(f"/minutes/{audit_fixture['own_minute']}")
    assert resp.status_code == 200

    rows = await _audit_rows(audit_fixture["own_transcription"])
    assert len(rows) == 1
    assert rows[0].resource_type == ResourceType.MINUTE
    assert rows[0].event_metadata["access_basis"] == AccessBasis.OWN


@pytest.mark.asyncio(loop_scope="session")
async def test_unauthorized_view_is_404_and_not_logged():
    """A transcription the caller can't see at all is a 404 with no audit row."""
    stranger_id = uuid.uuid4()
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        stranger = await get_or_create_user(session, "audit-stranger@example.com")
        orphan = Transcription(id=stranger_id, user_id=stranger.id, org_id=None, title="Private")
        session.add(orphan)
        await session.commit()

    async with get_test_client() as ac:
        resp = await ac.get(f"/transcriptions/{stranger_id}")
    assert resp.status_code == 404
    assert await _audit_rows(stranger_id) == []

    async with AsyncSession(async_engine) as session:
        await session.exec(delete(Transcription).where(Transcription.id == stranger_id))
        await session.commit()


@pytest.mark.asyncio(loop_scope="session")
async def test_audit_log_read_returns_entries_for_file_admin(audit_fixture):
    # Generate one privileged view (ANY) to log, via a real GET with a reason.
    async with get_test_client() as ac:
        await ac.get(
            f"/transcriptions/{audit_fixture['org_transcription']}",
            headers={"X-Access-Reason": "Routine check"},
        )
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
    assert entry["actor_email"] == get_user_info(None).email.lower()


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
        resource_owner_user_id=audit_fixture["other"],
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
async def test_org_audit_log_excludes_content_moved_in_after_the_event(audit_fixture):
    """The org view returns only events tagged with the org at write time."""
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
            resource_owner_user_id=caller.id,
            metadata={"transcription_id": str(moved_tx_id)},
        )

    try:
        async with get_test_client() as ac:
            resp = await ac.get(f"/organisations/{audit_fixture['org']}/audit-log")
        assert resp.status_code == 200
        resource_ids = {item["resource_id"] for item in resp.json()["items"]}
        assert str(moved_tx_id) not in resource_ids
    finally:
        async with AsyncSession(async_engine) as session:
            await session.exec(delete(AuditLog).where(AuditLog.resource_id == moved_tx_id))
            await session.exec(delete(Transcription).where(Transcription.id == moved_tx_id))
            await session.commit()


@pytest.mark.asyncio(loop_scope="session")
async def test_transcription_audit_log_survives_child_deletion(audit_fixture):
    """A child (e.g. minute) event stays visible in the transcription log after
    the child is deleted, because grouping is on the metadata transcription_id,
    not a live lookup of the child's id."""
    caller_email = get_user_info(None).email.lower()
    await _seed_event(
        actor_id=audit_fixture["caller"],
        actor_email=caller_email,
        resource_id=audit_fixture["own_minute"],
        access_basis=AccessBasis.OWN,
        resource_owner_user_id=audit_fixture["caller"],
        transcription_id=audit_fixture["own_transcription"],
    )

    # Delete the child minute — its audit row must remain reachable.
    async with AsyncSession(async_engine) as session:
        await session.exec(delete(Minute).where(Minute.id == audit_fixture["own_minute"]))
        await session.commit()

    async with get_test_client() as ac:
        resp = await ac.get(f"/transcriptions/{audit_fixture['own_transcription']}/audit-log")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total_count"] == 1
    assert body["items"][0]["resource_id"] == str(audit_fixture["own_minute"])


@pytest.mark.asyncio(loop_scope="session")
async def test_user_audit_log_returns_events_on_own_content(audit_fixture):
    """The user log surfaces events on the caller's content by anyone, keyed on
    resource_owner_user_id."""
    caller_email = get_user_info(None).email.lower()
    # An admin (the 'other' user) viewing the caller's content.
    await _seed_event(
        actor_id=audit_fixture["other"],
        actor_email=OTHER_OWNER_EMAIL,
        resource_id=audit_fixture["own_transcription"],
        access_basis=AccessBasis.ANY,
        resource_owner_user_id=audit_fixture["caller"],
        reason="Support request",
    )
    # An event on someone else's content must NOT appear in the caller's log.
    await _seed_event(
        actor_id=audit_fixture["caller"],
        actor_email=caller_email,
        resource_id=audit_fixture["org_transcription"],
        access_basis=AccessBasis.ANY,
        resource_owner_user_id=audit_fixture["other"],
        reason="Routine check",
    )

    async with get_test_client() as ac:
        resp = await ac.get("/users/me/audit-log")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total_count"] == 1
    entry = body["items"][0]
    assert entry["resource_owner_user_id"] == str(audit_fixture["caller"])
    assert entry["actor_user_id"] == str(audit_fixture["other"])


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
