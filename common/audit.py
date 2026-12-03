import logging
from datetime import timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Any
from uuid import UUID

import sentry_sdk
from sqlalchemy.sql.functions import now
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from common.authz import AccessBasis

if TYPE_CHECKING:
    from common.database.postgres_models import AuditLog, ResourceType, User

logger = logging.getLogger(__name__)

# Repeat VIEWs by the same actor collapse into the first log to avoid noise.
AUDIT_DEDUP_WINDOW = timedelta(minutes=30)


class AuditEventType(StrEnum):
    VIEW = "view"
    EXPORT = "export"


async def record_audit_event(
    session: AsyncSession,
    *,
    actor: "User",
    event_type: AuditEventType,
    access_basis: AccessBasis,
    org_id: UUID | None = None,
    resource_type: "ResourceType | None" = None,
    resource_id: UUID | None = None,
    resource_owner_user_id: UUID | None = None,
    metadata: dict[str, Any] | None = None,
    blocking: bool = True,
) -> "AuditLog | None":
    """Write an audit log row.

    VIEWs by the same actor within an AUDIT_DEDUP_WINDOW window are deduplicated
    to avoid noise in the log.

    ``actor.email`` is snapshotted so the row stays readable if the user is
    later renamed or deleted.

    If blocking=True, audit log write failure causes the caller to fail (to
    prevent actions without logging an audit event).

    If blocking=False, audit log write failure doesn't block the caller's
    action (best effort). Write failure still logged/DB TX rolled back.
    """
    from common.database.postgres_models import AuditLog

    if event_type == AuditEventType.VIEW:
        existing = (
            await session.exec(
                select(AuditLog)
                .where(
                    AuditLog.actor_user_id == actor.id,
                    col(AuditLog.event_type) == event_type,
                    col(AuditLog.resource_type) == resource_type,
                    AuditLog.resource_id == resource_id,
                    col(AuditLog.created_datetime) >= now() - AUDIT_DEDUP_WINDOW,
                )
                .order_by(col(AuditLog.created_datetime).desc())
                .limit(1)
            )
        ).first()
        if existing is not None:
            return existing

    entry = AuditLog(
        org_id=org_id,
        resource_type=resource_type,
        resource_id=resource_id,
        resource_owner_user_id=resource_owner_user_id,
        actor_user_id=actor.id,
        event_type=event_type,
        event_metadata={
            **(metadata or {}),
            "actor_email": actor.email,
            "access_basis": str(access_basis),
        },
    )
    session.add(entry)
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        if blocking:
            raise
        logger.exception("Best-effort audit write failed (event_type=%s, basis=%s)", event_type, access_basis)
        sentry_sdk.capture_exception()
        return None
    await session.refresh(entry)
    return entry
