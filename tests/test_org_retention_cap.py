"""Org-level retention cap: effective retention for org content is min(user, org).

Mirrors test_cleanup_retention's rollback-isolated activity harness.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlmodel import col, select, update
from sqlmodel.ext.asyncio.session import AsyncSession
from temporalio.testing import ActivityEnvironment

from common.database.postgres_database import async_engine
from common.database.postgres_models import Organisation, Transcription, User
from common.workflows.activities import cleanup


@pytest.mark.asyncio(loop_scope="session")
async def test_org_retention_caps_effective_retention(monkeypatch):
    # (user_days, org_days, is_org_owned) -> age in days at which content should be KEPT
    # (i.e. not yet expired). We create one transcription just under and one just over
    # the expected effective retention and assert only the fresh one survives.
    #
    # effective = min(user, org) for org content (None = no limit); user only for personal.
    cases = [
        # org cap stricter than user -> org (30) wins
        ("user90_org30", 90, 30, True, 30),
        # user stricter than org -> user (25) wins
        ("user25_org30", 25, 30, True, 25),
        # personal content ignores org cap -> user (90) applies even though an org value exists
        ("personal_user90", 90, 30, False, 90),
        # both None -> kept forever (use a huge age; must survive)
        ("both_none", None, None, True, None),
        # user None, org 30 -> org cap applies
        ("userNone_org30", None, 30, True, 30),
        # org None, user 30 -> user applies
        ("user30_orgNone", 30, None, True, 30),
    ]

    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        monkeypatch.setattr(
            cleanup, "AsyncSession", lambda _: AsyncSession(connection, join_transaction_mode="create_savepoint")
        )
        try:
            now = datetime.now(UTC)
            kept_ids: set = set()
            deleted_ids: set = set()
            all_user_ids: list = []

            async with AsyncSession(connection, expire_on_commit=False) as session:
                for key, user_days, org_days, is_org_owned, effective in cases:
                    user = User(email=f"orgret-{key}-{uuid4().hex}@dsit.gov.uk", data_retention_days=user_days)
                    session.add(user)
                    await session.flush()
                    if user_days is None:
                        await session.exec(update(User).where(User.id == user.id).values(data_retention_days=None))
                    all_user_ids.append(user.id)

                    org = Organisation(name=f"orgret-{key}-{uuid4().hex}", data_retention_days=org_days)
                    session.add(org)
                    await session.flush()
                    owning_org_id = org.id if is_org_owned else None

                    if effective is None:
                        # No limit: even very old content is kept.
                        old = Transcription(
                            user_id=user.id, org_id=owning_org_id, created_datetime=now - timedelta(days=9999)
                        )
                        session.add(old)
                        await session.flush()
                        kept_ids.add(old.id)
                        continue

                    fresh = Transcription(
                        user_id=user.id, org_id=owning_org_id, created_datetime=now - timedelta(days=effective - 1)
                    )
                    stale = Transcription(
                        user_id=user.id, org_id=owning_org_id, created_datetime=now - timedelta(days=effective + 1)
                    )
                    session.add(fresh)
                    session.add(stale)
                    await session.flush()
                    kept_ids.add(fresh.id)
                    deleted_ids.add(stale.id)
                await session.flush()

            await ActivityEnvironment().run(cleanup.cleanup_old_records)

            async with AsyncSession(connection) as session:
                remaining = set(
                    (
                        await session.exec(select(Transcription.id).where(col(Transcription.user_id).in_(all_user_ids)))
                    ).all()
                )
            assert kept_ids <= remaining, "content within effective retention was wrongly deleted"
            assert remaining.isdisjoint(deleted_ids), "content past effective retention was not deleted"
        finally:
            await transaction.rollback()
