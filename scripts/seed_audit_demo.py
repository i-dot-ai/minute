"""Seed demo data for the content-access-audit feature.

Creates:
  - an org "Policy Team";
  - the demo/file-admin user (defaults to name.surname@domain.gov.uk) as a
    MEMBER + FILE_ADMIN in that org;
  - a colleague user who owns a transcription in that org;
  - a personal transcription owned by the demo user;
each transcription COMPLETED with dialogue + one minute version so the UI
renders fully.

It also seeds a spread of audit-log rows so the three audit views are populated
without having to generate every event by hand - covering the delete and expiry
(retention) event types across their render states (own vs admin vs system
actor; title snapshotted for deleted content vs a legacy row with no snapshot).

Run:  POSTGRES_HOST=localhost .venv/bin/python -m scripts.seed_audit_demo
Idempotent: clears any prior demo rows (and seeded audit rows) first.
"""

import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta

from sqlmodel import col, delete, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from common.audit import AuditEventType
from common.authz import AccessBasis, RoleName
from common.database.postgres_database import async_engine
from common.database.postgres_models import (
    AuditLog,
    ContentSource,
    JobStatus,
    Membership,
    Minute,
    MinuteVersion,
    Organisation,
    ResourceType,
    Transcription,
    User,
)

ADMIN_EMAIL = os.environ.get("LOCAL_DEV_USER_EMAIL", "name.surname@domain.gov.uk")
COLLEAGUE_EMAIL = "alex.colleague@domain.gov.uk"
ORG_NAME = "Policy Team (audit demo)"

DIALOGUE = [
    {
        "speaker": "Chair",
        "text": "Welcome everyone, let's begin the budget review.",
        "start_time": 0.0,
        "end_time": 4.2,
    },
    {
        "speaker": "Alex",
        "text": "Thanks. The headline figure is up 3% on last quarter.",
        "start_time": 4.2,
        "end_time": 9.1,
    },
    {"speaker": "Chair", "text": "Noted. Let's action the follow-ups by Friday.", "start_time": 9.1, "end_time": 13.0},
]

SUMMARY_HTML = (
    "<h2>Budget review</h2><ul>"
    "<li>Headline figure up 3% on last quarter.</li>"
    "<li>Follow-ups to be actioned by Friday.</li>"
    "</ul>"
)


async def _get_or_create_user(session: AsyncSession, email: str) -> User:
    user = (await session.exec(select(User).where(User.email == email))).first()
    if user is None:
        user = User(email=email, display_name=email.split("@")[0].replace(".", " ").title())
        session.add(user)
        await session.flush()
    return user


async def _completed_transcription(session: AsyncSession, *, owner: User, org_id, title: str) -> Transcription:
    tx = Transcription(
        user_id=owner.id,
        org_id=org_id,
        title=title,
        status=JobStatus.COMPLETED,
        dialogue_entries=DIALOGUE,
    )
    session.add(tx)
    await session.flush()
    minute = Minute(transcription_id=tx.id, template_name="General")
    session.add(minute)
    await session.flush()
    session.add(
        MinuteVersion(
            minute_id=minute.id,
            html_content=SUMMARY_HTML,
            status=JobStatus.COMPLETED,
            content_source=ContentSource.INITIAL_GENERATION,
        )
    )
    return tx


async def _seed_audit_events(
    session: AsyncSession, *, admin: User, colleague: User, own_tx: Transcription, org: Organisation
) -> None:
    """Seed a spread of audit rows so the create/delete/expiry/edit/org-change/
    membership states are visible without generating each event by hand.

    Rows are inserted directly (not via ``record_audit_event``) so timestamps can
    be staggered. ``actor=None`` is a system actor (retention expiry): no actor_email,
    and the UI renders "System" from the system access basis. A random grouping
    ``transcription_id`` with a ``snapshot_title`` mimics content that has since been
    deleted: the read path flags it ``transcription_deleted`` and the UI shows the
    snapshotted title struck through; without a snapshot it falls back to "-". Edit
    rows group under the surviving ``own_tx`` so the live title shows. Org-change
    rows carry no transcription, just a snapshotted ``org_name``. Membership-change
    rows additionally snapshot the affected ``member_email`` and, for role changes,
    the ``changed_roles`` + ``role_action``.
    """
    now = datetime.now(UTC)
    # own_tx's minute, so a summary edit can be logged against the minute (as
    # create_minute_version does) while still grouping under the transcription.
    own_minute_id = (await session.exec(select(Minute.id).where(Minute.transcription_id == own_tx.id))).first()

    def _row(
        *,
        actor: User | None,
        minutes_ago: int,
        event_type: AuditEventType,
        access_basis: AccessBasis,
        snapshot_title: str | None = None,
        on: Transcription | None = None,
        resource_type: ResourceType = ResourceType.TRANSCRIPTION,
        resource_id: uuid.UUID | None = None,
        extra_metadata: dict | None = None,
    ) -> AuditLog:
        # ``on`` groups the row under a surviving transcription (live title shows);
        # left None it uses a random id, mimicking since-deleted content (the read
        # path then flags it ``transcription_deleted``). ``resource_type``/
        # ``resource_id`` default to the transcription; override for child-resource
        # events (e.g. a summary edit logs against its minute).
        grouping_id = on.id if on is not None else uuid.uuid4()
        metadata: dict = {"transcription_id": str(grouping_id), "access_basis": str(access_basis)}
        if actor is not None:
            metadata["actor_email"] = actor.email
        if snapshot_title is not None:
            metadata["transcription_title"] = snapshot_title
        if extra_metadata:
            metadata.update(extra_metadata)
        return AuditLog(
            created_datetime=now - timedelta(minutes=minutes_ago),
            org_id=own_tx.org_id,
            resource_type=resource_type,
            resource_id=resource_id if resource_id is not None else grouping_id,
            resource_owner_user_id=admin.id,
            actor_user_id=actor.id if actor is not None else None,
            event_type=event_type,
            event_metadata=metadata,
        )

    def _org_row(
        *,
        actor: User,
        minutes_ago: int,
        event_type: AuditEventType,
        changed_fields: list[str] | None = None,
    ) -> AuditLog:
        # Org-change rows: admin-scoped (ANY), carry a snapshotted ``org_name`` and
        # no ``transcription_id`` (so the "Meeting" column falls back to "-"). The
        # resource is the org itself; there's no resource owner.
        metadata: dict = {"org_name": org.name, "access_basis": str(AccessBasis.ANY), "actor_email": actor.email}
        if changed_fields:
            metadata["changed_fields"] = changed_fields
        return AuditLog(
            created_datetime=now - timedelta(minutes=minutes_ago),
            org_id=org.id,
            resource_type=ResourceType.ORGANISATION,
            resource_id=org.id,
            resource_owner_user_id=None,
            actor_user_id=actor.id,
            event_type=event_type,
            event_metadata=metadata,
        )

    def _membership_row(
        *,
        actor: User,
        member: User,
        minutes_ago: int,
        event_type: AuditEventType,
        changed_roles: list[str] | None = None,
        role_action: str | None = None,
    ) -> AuditLog:
        # Membership-change rows: admin-scoped (ANY). ``member`` is the affected
        # user (shown under "Membership" in the Content column); ``changed_roles``
        # + ``role_action`` describe a grant/revoke. No ``transcription_id``. The
        # resource is the membership row - a random id stands in for the demo.
        metadata: dict = {
            "org_name": org.name,
            "access_basis": str(AccessBasis.ANY),
            "actor_email": actor.email,
            "member_email": member.email,
            "member_user_id": str(member.id),
        }
        if changed_roles:
            metadata["changed_roles"] = changed_roles
        if role_action is not None:
            metadata["role_action"] = role_action
        return AuditLog(
            created_datetime=now - timedelta(minutes=minutes_ago),
            org_id=org.id,
            resource_type=ResourceType.MEMBERSHIP,
            resource_id=uuid.uuid4(),
            resource_owner_user_id=None,
            actor_user_id=actor.id,
            event_type=event_type,
            event_metadata=metadata,
        )

    rows = [
        # CREATE: you create a meeting (one row per meeting-create). Grouped under
        # the surviving own_tx so the live title shows under "Meeting".
        _row(
            actor=admin,
            minutes_ago=180,
            event_type=AuditEventType.CREATE,
            access_basis=AccessBasis.OWN,
            on=own_tx,
        ),
        # CREATE: an extra summary added to that meeting (resource_type=minute).
        _row(
            actor=admin,
            minutes_ago=150,
            event_type=AuditEventType.CREATE,
            access_basis=AccessBasis.OWN,
            on=own_tx,
            resource_type=ResourceType.MINUTE,
            resource_id=own_minute_id,
        ),
        # DELETE: you delete your own content (OWN basis, no "(Admin)"); title
        # snapshotted so the "Meeting" column shows it struck through once gone.
        _row(
            actor=admin,
            minutes_ago=8,
            event_type=AuditEventType.DELETE,
            access_basis=AccessBasis.OWN,
            snapshot_title="Draft agenda (deleted by me)",
        ),
        # DELETE: an admin deleting a colleague's content (ANY basis -> "(Admin)").
        _row(
            actor=colleague,
            minutes_ago=45,
            event_type=AuditEventType.DELETE,
            access_basis=AccessBasis.ANY,
            snapshot_title="Colleague's superseded notes (deleted by an admin)",
        ),
        # DELETE: a legacy row with no title snapshot - "Meeting" falls back to "-".
        _row(
            actor=admin,
            minutes_ago=400,
            event_type=AuditEventType.DELETE,
            access_basis=AccessBasis.OWN,
        ),
        # EXPIRY: system-driven retention deletion ("System" actor, no email).
        _row(
            actor=None,
            minutes_ago=600,
            event_type=AuditEventType.EXPIRY,
            access_basis=AccessBasis.SYSTEM,
            snapshot_title="Q1 planning call (expired after retention window)",
        ),
        # EDIT: your own edit of your own (surviving) transcription. changed_fields
        # drives the "Changed: title, transcript" secondary line in the Event cell.
        _row(
            actor=admin,
            minutes_ago=12,
            event_type=AuditEventType.EDIT,
            access_basis=AccessBasis.OWN,
            on=own_tx,
            extra_metadata={"changed_fields": ["title", "dialogue_entries"]},
        ),
        # EDIT: an admin editing a colleague's content (ANY basis -> "(Admin)").
        _row(
            actor=colleague,
            minutes_ago=130,
            event_type=AuditEventType.EDIT,
            access_basis=AccessBasis.ANY,
            on=own_tx,
            extra_metadata={"changed_fields": ["meeting_datetime"]},
        ),
        # EDIT: a summary edit (new minute version), logged against the MINUTE. No
        # changed_fields (so no "Changed:" line); content_source notes manual vs AI.
        _row(
            actor=admin,
            minutes_ago=20,
            event_type=AuditEventType.EDIT,
            access_basis=AccessBasis.OWN,
            on=own_tx,
            resource_type=ResourceType.MINUTE,
            resource_id=own_minute_id,
            extra_metadata={"content_source": "manual_edit"},
        ),
        # CREATE: the org being created ("Created" verb, "Org: ..." line).
        _org_row(
            actor=admin,
            minutes_ago=1440,
            event_type=AuditEventType.CREATE,
        ),
        # EDIT: an org settings change - name + retention - with a "Changed:" line.
        _org_row(
            actor=admin,
            minutes_ago=90,
            event_type=AuditEventType.EDIT,
            changed_fields=["name", "data_retention_days"],
        ),
        # DELETE: an org archive ("Deleted" verb).
        _org_row(
            actor=admin,
            minutes_ago=3,
            event_type=AuditEventType.DELETE,
        ),
        # Membership changes (the colleague is the affected member) -------------
        # CREATE: a member added to the org.
        _membership_row(
            actor=admin,
            member=colleague,
            minutes_ago=1400,
            event_type=AuditEventType.CREATE,
        ),
        # EDIT: a role granted ("Role granted: file admin").
        _membership_row(
            actor=admin,
            member=colleague,
            minutes_ago=75,
            event_type=AuditEventType.EDIT,
            changed_roles=["file_admin"],
            role_action="granted",
        ),
        # EDIT: a role revoked ("Role removed: file admin").
        _membership_row(
            actor=admin,
            member=colleague,
            minutes_ago=40,
            event_type=AuditEventType.EDIT,
            changed_roles=["file_admin"],
            role_action="removed",
        ),
        # DELETE: a member removed from the org.
        _membership_row(
            actor=admin,
            member=colleague,
            minutes_ago=2,
            event_type=AuditEventType.DELETE,
        ),
    ]
    session.add_all(rows)
    await session.flush()


async def main() -> None:
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        admin = await _get_or_create_user(session, ADMIN_EMAIL)
        colleague = await _get_or_create_user(session, COLLEAGUE_EMAIL)

        # Clear any prior demo org + its content for idempotency.
        existing = (await session.exec(select(Organisation).where(Organisation.name == ORG_NAME))).all()
        for org in existing:
            tx_ids = list((await session.exec(select(Transcription.id).where(Transcription.org_id == org.id))).all())
            if tx_ids:
                # Audit rows are a soft reference (no FK) grouped by the
                # transcription_id stamped into their metadata, so clear them by
                # that key. This catches every event for the transcription and
                # its children - including rows whose content was already
                # deleted, which an id-based sweep of live child rows would miss.
                await session.exec(
                    delete(AuditLog).where(
                        AuditLog.event_metadata["transcription_id"].astext.in_([str(tx_id) for tx_id in tx_ids])
                    )
                )
                await session.exec(delete(Transcription).where(Transcription.org_id == org.id))
            await session.exec(delete(Membership).where(Membership.org_id == org.id))
            await session.exec(delete(Organisation).where(Organisation.id == org.id))
        await session.flush()

        org = Organisation(name=ORG_NAME)
        session.add(org)
        await session.flush()

        session.add(
            Membership(
                user_id=admin.id,
                org_id=org.id,
                is_active=True,
                roles=[RoleName.MEMBER, RoleName.FILE_ADMIN],
            )
        )
        session.add(Membership(user_id=colleague.id, org_id=org.id, is_active=True, roles=[RoleName.MEMBER]))

        # Also clear any prior seeded audit rows by actor/owner. The delete/expiry
        # rows carry a random grouping id and point at content that never existed,
        # so the transcription_id sweep above can't reach them.
        await session.exec(
            delete(AuditLog).where(
                or_(
                    col(AuditLog.actor_user_id).in_([admin.id, colleague.id]),
                    col(AuditLog.resource_owner_user_id).in_([admin.id, colleague.id]),
                )
            )
        )
        await session.flush()

        own_tx = await _completed_transcription(session, owner=admin, org_id=org.id, title="My 1:1 notes (owned by me)")
        others_tx = await _completed_transcription(
            session, owner=colleague, org_id=org.id, title="Alex's budget review (owned by colleague)"
        )
        await _seed_audit_events(session, admin=admin, colleague=colleague, own_tx=own_tx, org=org)
        await session.commit()

        _print_summary(org=org, admin=admin, colleague=colleague, own_tx=own_tx, others_tx=others_tx)


def _print_summary(
    *, org: Organisation, admin: User, colleague: User, own_tx: Transcription, others_tx: Transcription
) -> None:
    """Print the seeded entities + test flows + the audit states on offer."""
    print("Seeded audit demo:")
    print(f"  org:            {org.name} ({org.id})")
    print(f"  admin user:     {admin.email}  roles=[member, file_admin]")
    print(f"  colleague user: {colleague.email}  roles=[member]")
    print(f"  OWN transcription (admin owns):    {own_tx.id}")
    print(f"  OTHERS transcription (colleague):  {others_tx.id}")
    print()
    print("Test flows (you are the admin user locally):")
    print(f"  1. View your own content:   /transcriptions/{own_tx.id}")
    print("     -> owner (OWN) VIEW audit row, no reason")
    print(f"  2. View a colleague's:      /transcriptions/{others_tx.id}")
    print("     -> file-admin (ANY) access, prompts for a reason, logs it")
    print(f"  3. Per-file audit log:      /transcriptions/{own_tx.id}/audit-log")
    print(f"                              /transcriptions/{others_tx.id}/audit-log")
    print(f"  4. Org-wide audit log:      /organisations/{org.id}/audit-log")
    print("     -> every audit-worthy event across the org (file-admin only)")
    print()
    print("Seeded audit rows (visible in the org + your activity logs):")
    print("  - Created: a meeting (Transcription) + an extra summary (Minute),")
    print("    grouped under the surviving meeting so the live title shows.")
    print("  - Deleted: OWN (struck-through snapshot title) + ANY ('(Admin)') + a")
    print("    legacy row with no snapshot (falls back to '-').")
    print("  - Expired: a 'System' actor retention deletion (struck-through title).")
    print("  - Edited: OWN + ANY ('(Admin)') with a 'Changed: ...' line, plus a")
    print("    summary edit (minute version) that shows just 'Edited'.")
    print("  - Org changes: Created + Edited ('Changed: name, retention period')")
    print("    + Deleted (archive), all admin-scoped with an 'Org: ...' line.")
    print("  - Membership changes: member added (Created) + role granted/removed")
    print("    (Edited, 'Role granted/removed: ...') + member removed (Deleted),")
    print("    with the affected member's email shown under 'Membership'.")
    print("  Edit or delete content live (your own, or a colleague's as a file-admin)")
    print("  to add fresh rows.")


if __name__ == "__main__":
    asyncio.run(main())
