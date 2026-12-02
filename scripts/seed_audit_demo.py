"""Seed demo data for the content-access-audit feature.

Creates:
  - an org "Policy Team";
  - the demo/file-admin user (defaults to name.surname@domain.gov.uk) as a
    MEMBER + FILE_ADMIN in that org;
  - a colleague user who owns a transcription in that org;
  - a personal transcription owned by the demo user;
each transcription COMPLETED with dialogue + one minute version so the UI
renders fully.

Run:  POSTGRES_HOST=localhost .venv/bin/python -m scripts.seed_audit_demo
Idempotent: clears any prior demo rows first.
"""

import asyncio
import os

from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from common.authz import RoleName
from common.database.postgres_database import async_engine
from common.database.postgres_models import (
    AuditLog,
    ContentSource,
    JobStatus,
    Membership,
    Minute,
    MinuteVersion,
    Organisation,
    Recording,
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


async def main() -> None:
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        admin = await _get_or_create_user(session, ADMIN_EMAIL)
        colleague = await _get_or_create_user(session, COLLEAGUE_EMAIL)

        # Clear any prior demo org + its content for idempotency.
        existing = (await session.exec(select(Organisation).where(Organisation.name == ORG_NAME))).all()
        for org in existing:
            tx_ids = list((await session.exec(select(Transcription.id).where(Transcription.org_id == org.id))).all())
            if tx_ids:
                # Audit rows reference content via resource_id (soft ref, no FK),
                # so they aren't cascade-deleted with the transcription. Clear
                # them explicitly across the whole content tree (transcriptions
                # plus their recordings/minutes/minute-versions).
                minute_ids = list(
                    (await session.exec(select(Minute.id).where(col(Minute.transcription_id).in_(tx_ids)))).all()
                )
                recording_ids = list(
                    (await session.exec(select(Recording.id).where(col(Recording.transcription_id).in_(tx_ids)))).all()
                )
                version_ids = (
                    list(
                        (
                            await session.exec(
                                select(MinuteVersion.id).where(col(MinuteVersion.minute_id).in_(minute_ids))
                            )
                        ).all()
                    )
                    if minute_ids
                    else []
                )
                resource_ids = [*tx_ids, *recording_ids, *minute_ids, *version_ids]
                await session.exec(delete(AuditLog).where(col(AuditLog.resource_id).in_(resource_ids)))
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

        own_tx = await _completed_transcription(session, owner=admin, org_id=org.id, title="My 1:1 notes (owned by me)")
        others_tx = await _completed_transcription(
            session, owner=colleague, org_id=org.id, title="Alex's budget review (owned by colleague)"
        )
        await session.commit()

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


if __name__ == "__main__":
    asyncio.run(main())
