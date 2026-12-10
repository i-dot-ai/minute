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
from sqlmodel import col, delete, or_, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from common.audit import AUDIT_DEDUP_WINDOW, AUDIT_GRANT_TTL, AuditEventType, record_audit_event
from common.auth import get_user_info
from common.authz import AccessBasis, RoleName
from common.database.postgres_database import async_engine
from common.database.postgres_models import (
    AuditLog,
    JobStatus,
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
        # `other` has a display name (tests name resolution); `caller` has none
        # (tests the email fallback). Cleared explicitly so a dev seed that set a
        # name on the shared dummy user can't make this non-deterministic.
        other.display_name = "Other Owner"
        caller.display_name = None
        session.add_all([other, caller])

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
        org_minute = Minute(transcription_id=org_transcription.id, template_name="General")
        session.add_all([own_minute, org_minute])
        await session.commit()

        data = {
            "org": org.id,
            "org_transcription": org_transcription.id,
            "own_transcription": own_transcription.id,
            "own_minute": own_minute.id,
            "org_minute": org_minute.id,
            "caller": caller.id,
            "other": other.id,
        }

    yield data

    async with AsyncSession(async_engine) as session:
        tx_ids = [data["org_transcription"], data["own_transcription"]]
        resource_ids = [*tx_ids, data["own_minute"], data["org_minute"]]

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


def _grant_url(org_id: uuid.UUID) -> str:
    """The org-scoped endpoint the client POSTs an access grant to."""
    return f"/organisations/{org_id}/audit-access-grants"


def _grant_body(transcription_id: uuid.UUID, reason: str, action: str = "read") -> dict:
    """The POST body the client sends to record an exceptional-access grant,
    built from the scope the 403 returns."""
    return {"scope": {"type": "transcription", "id": str(transcription_id), "action": action}, "reason": reason}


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
    detail = resp.json()["detail"]
    assert detail["code"] == "audit_reason_required"
    # Scope lets the client key the reason by transcription + action, and tells
    # it which org to POST the grant under.
    assert detail["scope"] == {
        "type": "transcription",
        "id": str(audit_fixture["org_transcription"]),
        "org_id": str(audit_fixture["org"]),
        "action": "read",
    }

    assert await _audit_rows(audit_fixture["org_transcription"]) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_file_admin_minute_view_without_reason_returns_transcription_scope(audit_fixture):
    """A child route (a minute) groups its reason prompt under the parent transcription.

    The minute path carries no transcription id, so the 403 scope must resolve it
    server-side - this is the grouping the client keys the reason by.
    """
    async with get_test_client() as ac:
        resp = await ac.get(f"/minutes/{audit_fixture['org_minute']}")
    assert resp.status_code == 403
    detail = resp.json()["detail"]
    assert detail["code"] == "audit_reason_required"
    assert detail["scope"] == {
        "type": "transcription",
        "id": str(audit_fixture["org_transcription"]),
        "org_id": str(audit_fixture["org"]),
        "action": "read",
    }

    assert await _audit_rows(audit_fixture["org_transcription"]) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_file_admin_view_with_grant_is_allowed_and_logged(audit_fixture):
    """With an active grant, the view is served and the VIEW row carries the
    grant's reason. The grant itself is also recorded as its own audit row."""
    tx_id = audit_fixture["org_transcription"]
    async with get_test_client() as ac:
        # No grant yet -> 403.
        assert (await ac.get(f"/transcriptions/{tx_id}")).status_code == 403
        # Record the grant, then retry.
        grant_resp = await ac.post(
            _grant_url(audit_fixture["org"]), json=_grant_body(tx_id, "Investigating a complaint")
        )
        resp = await ac.get(f"/transcriptions/{tx_id}")
        # A repeat within the window must not add another VIEW row.
        repeat = await ac.get(f"/transcriptions/{tx_id}")
    assert grant_resp.status_code == 204
    assert resp.status_code == 200
    assert repeat.status_code == 200

    rows = await _audit_rows(tx_id)
    grant_rows = [r for r in rows if r.event_type == AuditEventType.EXCEPTIONAL_ACCESS_GRANT]
    view_rows = [r for r in rows if r.event_type == AuditEventType.VIEW]
    assert len(grant_rows) == 1
    assert grant_rows[0].event_metadata.get("reason") == "Investigating a complaint"
    assert len(view_rows) == 1
    assert view_rows[0].event_metadata["access_basis"] == AccessBasis.ANY
    assert view_rows[0].event_metadata.get("reason") == "Investigating a complaint"


@pytest.mark.asyncio(loop_scope="session")
async def test_duplicate_grant_within_window_is_noop(audit_fixture):
    """A second grant POST for an already-active scope is a no-op 204: one grant
    row, and the first reason is preserved."""
    tx_id = audit_fixture["org_transcription"]
    async with get_test_client() as ac:
        first = await ac.post(_grant_url(audit_fixture["org"]), json=_grant_body(tx_id, "Investigating a complaint"))
        second = await ac.post(_grant_url(audit_fixture["org"]), json=_grant_body(tx_id, "A different reason"))
    assert first.status_code == 204
    assert second.status_code == 204

    grant_rows = [r for r in await _audit_rows(tx_id) if r.event_type == AuditEventType.EXCEPTIONAL_ACCESS_GRANT]
    assert len(grant_rows) == 1
    assert grant_rows[0].event_metadata.get("reason") == "Investigating a complaint"


@pytest.mark.asyncio(loop_scope="session")
async def test_blank_reason_grant_is_rejected(audit_fixture):
    """A grant POST with a blank/whitespace reason is a 422 and records nothing."""
    tx_id = audit_fixture["org_transcription"]
    async with get_test_client() as ac:
        resp = await ac.post(_grant_url(audit_fixture["org"]), json=_grant_body(tx_id, "   "))
    assert resp.status_code == 422
    assert await _audit_rows(tx_id) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_grant_covers_subresources_without_reprompting(audit_fixture):
    """One transcription-scoped grant lets the admin reach a child (minute)
    without a separate prompt, and the child's VIEW row carries the reason."""
    tx_id = audit_fixture["org_transcription"]
    minute_id = audit_fixture["org_minute"]
    async with get_test_client() as ac:
        # Child 403s without a grant...
        assert (await ac.get(f"/minutes/{minute_id}")).status_code == 403
        # ...grant on the parent transcription...
        await ac.post(_grant_url(audit_fixture["org"]), json=_grant_body(tx_id, "Support request"))
        # ...and now both the transcription and its child are reachable.
        assert (await ac.get(f"/transcriptions/{tx_id}")).status_code == 200
        assert (await ac.get(f"/minutes/{minute_id}")).status_code == 200

    rows = await _audit_rows(tx_id)
    minute_view = next(
        r for r in rows if r.event_type == AuditEventType.VIEW and r.resource_type == ResourceType.MINUTE
    )
    assert minute_view.event_metadata.get("reason") == "Support request"


@pytest.mark.asyncio(loop_scope="session")
async def test_expired_grant_reprompts(audit_fixture):
    """A grant older than AUDIT_GRANT_TTL no longer authorises - the GET 403s again."""
    tx_id = audit_fixture["org_transcription"]
    async with get_test_client() as ac:
        await ac.post(_grant_url(audit_fixture["org"]), json=_grant_body(tx_id, "Routine check"))
        assert (await ac.get(f"/transcriptions/{tx_id}")).status_code == 200

    # Backdate the grant row to just outside the TTL.
    async with AsyncSession(async_engine) as session:
        grant = (
            await session.exec(
                select(AuditLog).where(
                    AuditLog.event_metadata["transcription_id"].astext == str(tx_id),
                    col(AuditLog.event_type) == AuditEventType.EXCEPTIONAL_ACCESS_GRANT,
                )
            )
        ).one()
        grant.created_datetime = datetime.now(UTC) - AUDIT_GRANT_TTL - timedelta(minutes=1)
        session.add(grant)
        await session.commit()

    async with get_test_client() as ac:
        assert (await ac.get(f"/transcriptions/{tx_id}")).status_code == 403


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
async def test_owner_delete_is_logged_and_survives_deletion(audit_fixture):
    """Deleting own content logs a DELETE row that outlives the content itself."""
    tx_id = audit_fixture["own_transcription"]
    async with get_test_client() as ac:
        resp = await ac.delete(f"/transcriptions/{tx_id}")
    assert resp.status_code == 204

    rows = await _audit_rows(tx_id)
    assert len(rows) == 1
    assert rows[0].event_type == AuditEventType.DELETE
    assert rows[0].resource_type == ResourceType.TRANSCRIPTION
    assert rows[0].resource_id == tx_id
    assert rows[0].event_metadata["access_basis"] == AccessBasis.OWN
    assert rows[0].event_metadata["actor_email"] == get_user_info(None).email.lower()
    # The title is snapshotted so the "Meeting" column survives the deletion.
    assert rows[0].event_metadata["transcription_title"] == "My meeting"

    # The content is gone, but the audit row remains (soft references, no FK).
    async with AsyncSession(async_engine) as session:
        assert await session.get(Transcription, tx_id) is None


@pytest.mark.asyncio(loop_scope="session")
async def test_delete_row_surfaces_snapshot_title_and_deleted_flag(audit_fixture):
    """After content is deleted, its read-time row shows the snapshotted title
    and is flagged transcription_deleted."""
    tx_id = audit_fixture["own_transcription"]
    async with get_test_client() as ac:
        delete_resp = await ac.delete(f"/transcriptions/{tx_id}")
        assert delete_resp.status_code == 204
        resp = await ac.get("/users/me/audit-log")

    assert resp.status_code == 200
    entries = resp.json()["items"]
    delete_entry = next(e for e in entries if e["event_type"] == AuditEventType.DELETE)
    assert delete_entry["transcription_title"] == "My meeting"
    assert delete_entry["transcription_deleted"] is True


@pytest.mark.asyncio(loop_scope="session")
async def test_surviving_content_is_not_flagged_deleted(audit_fixture):
    """A row for content that still exists resolves the live title and is not
    flagged transcription_deleted."""
    async with get_test_client() as ac:
        view_resp = await ac.get(f"/transcriptions/{audit_fixture['own_transcription']}")
        assert view_resp.status_code == 200
        resp = await ac.get("/users/me/audit-log")

    assert resp.status_code == 200
    entry = resp.json()["items"][0]
    assert entry["transcription_title"] == "My meeting"
    assert entry["transcription_deleted"] is False


async def _mark_completed(transcription_id: uuid.UUID) -> None:
    """A fresh fixture transcription defaults to AWAITING_START (not editable);
    mark it COMPLETED so PATCH edits are allowed past the processing guard."""
    async with AsyncSession(async_engine) as session:
        await session.exec(
            update(Transcription).where(Transcription.id == transcription_id).values(status=JobStatus.COMPLETED)
        )
        await session.commit()


@pytest.mark.asyncio(loop_scope="session")
async def test_owner_edit_is_logged_with_changed_fields(audit_fixture):
    """Editing own content logs an EDIT row listing the changed field names."""
    tx_id = audit_fixture["own_transcription"]
    await _mark_completed(tx_id)
    async with get_test_client() as ac:
        resp = await ac.patch(f"/transcriptions/{tx_id}", json={"title": "Renamed meeting"})
    assert resp.status_code == 200

    rows = [r for r in await _audit_rows(tx_id) if r.event_type == AuditEventType.EDIT]
    assert len(rows) == 1
    assert rows[0].resource_type == ResourceType.TRANSCRIPTION
    assert rows[0].resource_id == tx_id
    assert rows[0].event_metadata["access_basis"] == AccessBasis.OWN
    assert rows[0].event_metadata["changed_fields"] == ["title"]
    # The new title is both applied and snapshotted.
    assert rows[0].event_metadata["transcription_title"] == "Renamed meeting"


@pytest.mark.asyncio(loop_scope="session")
async def test_edit_records_only_the_fields_that_changed(audit_fixture):
    """changed_fields reflects exactly the fields present in the request."""
    tx_id = audit_fixture["own_transcription"]
    await _mark_completed(tx_id)
    async with get_test_client() as ac:
        resp = await ac.patch(
            f"/transcriptions/{tx_id}",
            json={"title": "Two fields", "meeting_datetime": "2026-01-02T03:04:00Z"},
        )
    assert resp.status_code == 200

    rows = [r for r in await _audit_rows(tx_id) if r.event_type == AuditEventType.EDIT]
    assert len(rows) == 1
    assert set(rows[0].event_metadata["changed_fields"]) == {"title", "meeting_datetime"}


@pytest.mark.asyncio(loop_scope="session")
async def test_noop_edit_is_not_logged(audit_fixture):
    """A PATCH that changes nothing is not audit-worthy."""
    tx_id = audit_fixture["own_transcription"]
    await _mark_completed(tx_id)
    async with get_test_client() as ac:
        resp = await ac.patch(f"/transcriptions/{tx_id}", json={})
    assert resp.status_code == 200

    rows = [r for r in await _audit_rows(tx_id) if r.event_type == AuditEventType.EDIT]
    assert rows == []


@pytest.mark.asyncio(loop_scope="session")
async def test_edit_while_processing_is_rejected_and_not_logged(audit_fixture):
    """A 409 (editing while the transcription is processing) logs nothing."""
    tx_id = audit_fixture["own_transcription"]
    # Default fixture status is AWAITING_START, which the route rejects with 409.
    async with get_test_client() as ac:
        resp = await ac.patch(f"/transcriptions/{tx_id}", json={"title": "Nope"})
    assert resp.status_code == 409

    rows = [r for r in await _audit_rows(tx_id) if r.event_type == AuditEventType.EDIT]
    assert rows == []


@pytest.mark.asyncio(loop_scope="session")
async def test_minute_version_create_logs_edit_with_content_source(audit_fixture):
    """Editing a summary (adding a manual version) logs an EDIT row against the
    minute, noting the content source."""
    async with get_test_client() as ac:
        resp = await ac.post(
            f"/minutes/{audit_fixture['own_minute']}/versions",
            json={"html_content": "<p>edited</p>", "content_source": "manual_edit"},
        )
    assert resp.status_code == 200

    rows = [r for r in await _audit_rows(audit_fixture["own_transcription"]) if r.event_type == AuditEventType.EDIT]
    assert len(rows) == 1
    assert rows[0].resource_type == ResourceType.MINUTE
    assert rows[0].resource_id == audit_fixture["own_minute"]
    assert rows[0].event_metadata["content_source"] == "manual_edit"


@pytest.mark.asyncio(loop_scope="session")
async def test_minute_delete_is_logged(audit_fixture):
    """Deleting a minute logs a DELETE row with the minute resource type."""
    async with get_test_client() as ac:
        resp = await ac.delete(f"/minutes/{audit_fixture['own_minute']}")
    assert resp.status_code == 204

    rows = await _audit_rows(audit_fixture["own_transcription"])
    delete_rows = [r for r in rows if r.event_type == AuditEventType.DELETE]
    assert len(delete_rows) == 1
    assert delete_rows[0].resource_type == ResourceType.MINUTE
    assert delete_rows[0].resource_id == audit_fixture["own_minute"]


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
    # Generate one privileged view (ANY): record a grant, then GET the content.
    # Read it back from the org log (the transcription log hides the caller's own
    # events and access grants - see the dedicated exclusion tests).
    tx_id = audit_fixture["org_transcription"]
    async with get_test_client() as ac:
        await ac.post(_grant_url(audit_fixture["org"]), json=_grant_body(tx_id, "Routine check"))
        await ac.get(f"/transcriptions/{tx_id}")
        resp = await ac.get(f"/organisations/{audit_fixture['org']}/audit-log")

    assert resp.status_code == 200
    body = resp.json()
    # Both the grant and the view surface in the log.
    assert body["total_count"] == 2
    events = {item["event_type"]: item for item in body["items"]}
    assert AuditEventType.EXCEPTIONAL_ACCESS_GRANT in events
    view = events[AuditEventType.VIEW]
    assert view["resource_type"] == ResourceType.TRANSCRIPTION
    assert view["access_basis"] == AccessBasis.ANY
    assert view["reason"] == "Routine check"
    assert view["actor_user_id"] == str(audit_fixture["caller"])
    assert view["actor_email"] == get_user_info(None).email.lower()
    # Read-time enrichment: the grouping transcription's title is resolved.
    assert view["transcription_title"] == "Someone else's meeting"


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
    # Actor is the *other* user (the transcription log hides the caller's own
    # events), grouped under the colleague-owned transcription.
    await _seed_event(
        actor_id=audit_fixture["other"],
        actor_email=OTHER_OWNER_EMAIL,
        resource_id=audit_fixture["org_minute"],
        access_basis=AccessBasis.OWN,
        resource_owner_user_id=audit_fixture["other"],
        transcription_id=audit_fixture["org_transcription"],
    )

    # Delete the child minute — its audit row must remain reachable.
    async with AsyncSession(async_engine) as session:
        await session.exec(delete(Minute).where(Minute.id == audit_fixture["org_minute"]))
        await session.commit()

    async with get_test_client() as ac:
        resp = await ac.get(f"/transcriptions/{audit_fixture['org_transcription']}/audit-log")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total_count"] == 1
    assert body["items"][0]["resource_id"] == str(audit_fixture["org_minute"])


@pytest.mark.asyncio(loop_scope="session")
async def test_transcription_log_excludes_callers_own_events(audit_fixture):
    """The transcription log shows what *others* did; the caller's own views are hidden."""
    caller_email = get_user_info(None).email.lower()
    # One event by the caller, one by someone else, both on the same transcription.
    await _seed_event(
        actor_id=audit_fixture["caller"],
        actor_email=caller_email,
        resource_id=audit_fixture["org_transcription"],
        access_basis=AccessBasis.ANY,
        resource_owner_user_id=audit_fixture["other"],
        transcription_id=audit_fixture["org_transcription"],
        reason="Caller looked",
    )
    await _seed_event(
        actor_id=audit_fixture["other"],
        actor_email=OTHER_OWNER_EMAIL,
        resource_id=audit_fixture["org_transcription"],
        access_basis=AccessBasis.OWN,
        resource_owner_user_id=audit_fixture["other"],
        transcription_id=audit_fixture["org_transcription"],
    )

    async with get_test_client() as ac:
        resp = await ac.get(f"/transcriptions/{audit_fixture['org_transcription']}/audit-log")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total_count"] == 1
    assert body["items"][0]["actor_user_id"] == str(audit_fixture["other"])
    # Enrichment: the other user's display name resolves; the title is present.
    assert body["items"][0]["actor_display_name"] == "Other Owner"
    assert body["items"][0]["transcription_title"] == "Someone else's meeting"


@pytest.mark.asyncio(loop_scope="session")
async def test_transcription_log_excludes_access_grants_but_org_log_includes_them(audit_fixture):
    """Access-grant events belong to the org/personal logs, not the transcription one."""
    tx_id = audit_fixture["org_transcription"]
    async with get_test_client() as ac:
        await ac.post(_grant_url(audit_fixture["org"]), json=_grant_body(tx_id, "Routine check"))

        tx_log = (await ac.get(f"/transcriptions/{tx_id}/audit-log")).json()
        org_log = (await ac.get(f"/organisations/{audit_fixture['org']}/audit-log")).json()

    tx_events = {item["event_type"] for item in tx_log["items"]}
    org_events = {item["event_type"] for item in org_log["items"]}
    assert AuditEventType.EXCEPTIONAL_ACCESS_GRANT not in tx_events
    assert AuditEventType.EXCEPTIONAL_ACCESS_GRANT in org_events


@pytest.mark.asyncio(loop_scope="session")
async def test_audit_entry_falls_back_to_email_when_no_display_name(audit_fixture):
    """A user without a display name surfaces actor_display_name=None (UI falls back to email)."""
    # The caller has no display_name; an admin views their content so it lands on
    # the caller's user log.
    await _seed_event(
        actor_id=audit_fixture["caller"],
        actor_email=get_user_info(None).email.lower(),
        resource_id=audit_fixture["own_transcription"],
        access_basis=AccessBasis.OWN,
        resource_owner_user_id=audit_fixture["caller"],
        transcription_id=audit_fixture["own_transcription"],
    )

    async with get_test_client() as ac:
        resp = await ac.get("/users/me/audit-log")

    assert resp.status_code == 200
    entry = resp.json()["items"][0]
    assert entry["actor_display_name"] is None
    assert entry["actor_email"] == get_user_info(None).email.lower()


@pytest.mark.asyncio(loop_scope="session")
async def test_legacy_row_without_snapshot_title_is_none_but_flagged_deleted(audit_fixture):
    """A pre-snapshot row for deleted content resolves to transcription_title=None.

    Rows written before the title-snapshot change carry no snapshot, so once the
    transcription is deleted the title can't be resolved - but it is still
    flagged ``transcription_deleted`` so the UI can indicate the content is gone.
    """
    # Seed an event on the caller's own content (no title snapshot), then delete it.
    await _seed_event(
        actor_id=audit_fixture["other"],
        actor_email=OTHER_OWNER_EMAIL,
        resource_id=audit_fixture["own_transcription"],
        access_basis=AccessBasis.ANY,
        resource_owner_user_id=audit_fixture["caller"],
        transcription_id=audit_fixture["own_transcription"],
        reason="Support",
    )
    async with AsyncSession(async_engine) as session:
        await session.exec(delete(Transcription).where(Transcription.id == audit_fixture["own_transcription"]))
        await session.commit()

    async with get_test_client() as ac:
        resp = await ac.get("/users/me/audit-log")

    assert resp.status_code == 200
    entry = resp.json()["items"][0]
    assert entry["transcription_title"] is None
    assert entry["transcription_deleted"] is True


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


async def _set_membership_active(user_id: uuid.UUID, org_id: uuid.UUID, *, active: bool) -> None:
    async with AsyncSession(async_engine) as session:
        membership = (
            await session.exec(select(Membership).where(Membership.user_id == user_id, Membership.org_id == org_id))
        ).first()
        assert membership is not None
        membership.is_active = active
        session.add(membership)
        await session.commit()


async def _set_org_active(org_id: uuid.UUID, *, active: bool) -> None:
    async with AsyncSession(async_engine) as session:
        org = await session.get(Organisation, org_id)
        assert org is not None
        org.is_active = active
        session.add(org)
        await session.commit()


@pytest.mark.asyncio(loop_scope="session")
async def test_user_audit_log_shows_org_rows_while_member(audit_fixture):
    """While the caller is an active member of the org, their org-stamped rows
    appear in their activity log (alongside personal rows)."""
    caller_email = get_user_info(None).email.lower()
    # A row on the caller's own content, stamped with the org they're a member of.
    await _seed_event(
        actor_id=audit_fixture["caller"],
        actor_email=caller_email,
        resource_id=audit_fixture["org_transcription"],
        access_basis=AccessBasis.OWN,
        org_id=audit_fixture["org"],
        resource_owner_user_id=audit_fixture["caller"],
    )
    # A personal row (no org) on the caller's own content.
    await _seed_event(
        actor_id=audit_fixture["caller"],
        actor_email=caller_email,
        resource_id=audit_fixture["own_transcription"],
        access_basis=AccessBasis.OWN,
        org_id=None,
        resource_owner_user_id=audit_fixture["caller"],
    )

    async with get_test_client() as ac:
        resp = await ac.get("/users/me/audit-log")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total_count"] == 2
    org_ids = {item["org_id"] for item in body["items"]}
    assert org_ids == {str(audit_fixture["org"]), None}


@pytest.mark.asyncio(loop_scope="session")
async def test_user_audit_log_hides_org_rows_after_leaving(audit_fixture):
    """Once the caller leaves the org (membership inactive), their org-stamped
    rows drop out of their activity log, but personal rows remain - mirroring how
    org content itself disappears from their view."""
    caller_email = get_user_info(None).email.lower()
    await _seed_event(
        actor_id=audit_fixture["caller"],
        actor_email=caller_email,
        resource_id=audit_fixture["org_transcription"],
        access_basis=AccessBasis.OWN,
        org_id=audit_fixture["org"],
        resource_owner_user_id=audit_fixture["caller"],
    )
    await _seed_event(
        actor_id=audit_fixture["caller"],
        actor_email=caller_email,
        resource_id=audit_fixture["own_transcription"],
        access_basis=AccessBasis.OWN,
        org_id=None,
        resource_owner_user_id=audit_fixture["caller"],
    )

    await _set_membership_active(audit_fixture["caller"], audit_fixture["org"], active=False)

    async with get_test_client() as ac:
        resp = await ac.get("/users/me/audit-log")

    assert resp.status_code == 200
    body = resp.json()
    # Only the personal row survives.
    assert body["total_count"] == 1
    assert body["items"][0]["org_id"] is None


@pytest.mark.asyncio(loop_scope="session")
async def test_user_audit_log_hides_org_rows_when_org_archived(audit_fixture):
    """An archived org is also a loss of access: the caller's rows stamped with it
    drop out, personal rows remain."""
    caller_email = get_user_info(None).email.lower()
    await _seed_event(
        actor_id=audit_fixture["caller"],
        actor_email=caller_email,
        resource_id=audit_fixture["org_transcription"],
        access_basis=AccessBasis.OWN,
        org_id=audit_fixture["org"],
        resource_owner_user_id=audit_fixture["caller"],
    )
    await _seed_event(
        actor_id=audit_fixture["caller"],
        actor_email=caller_email,
        resource_id=audit_fixture["own_transcription"],
        access_basis=AccessBasis.OWN,
        org_id=None,
        resource_owner_user_id=audit_fixture["caller"],
    )

    # Membership stays active, but the org is archived.
    await _set_org_active(audit_fixture["org"], active=False)

    async with get_test_client() as ac:
        resp = await ac.get("/users/me/audit-log")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total_count"] == 1
    assert body["items"][0]["org_id"] is None


@pytest.mark.asyncio(loop_scope="session")
async def test_user_audit_log_personal_rows_survive_with_no_memberships(audit_fixture):
    """A caller with no active org memberships still sees their personal rows
    (empty active-org set must not hide org_id IS NULL rows)."""
    caller_email = get_user_info(None).email.lower()
    await _seed_event(
        actor_id=audit_fixture["caller"],
        actor_email=caller_email,
        resource_id=audit_fixture["own_transcription"],
        access_basis=AccessBasis.OWN,
        org_id=None,
        resource_owner_user_id=audit_fixture["caller"],
    )

    await _set_membership_active(audit_fixture["caller"], audit_fixture["org"], active=False)

    async with get_test_client() as ac:
        resp = await ac.get("/users/me/audit-log")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total_count"] == 1
    assert body["items"][0]["org_id"] is None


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
