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
AUDIT_DEDUP_WINDOW = timedelta(minutes=20)

# How long an exceptional-access grant stays active.
AUDIT_GRANT_TTL = timedelta(days=3)


class AuditEventType(StrEnum):
    VIEW = "view"
    EXPORT = "export"
    EXCEPTIONAL_ACCESS_GRANT = "exceptional_access_grant"
    CREATE = "create"
    DELETE = "delete"
    EXPIRY = "expiry"
    EDIT = "edit"


async def record_audit_event(
    session: AsyncSession,
    *,
    actor: "User | None",
    event_type: AuditEventType,
    access_basis: AccessBasis,
    org_id: UUID | None = None,
    resource_type: "ResourceType | None" = None,
    resource_id: UUID | None = None,
    resource_owner_user_id: UUID | None = None,
    metadata: dict[str, Any] | None = None,
    blocking: bool = True,
    commit: bool = True,
) -> "AuditLog | None":
    """Write an audit log row.

    VIEWs by the same actor within an AUDIT_DEDUP_WINDOW window are deduplicated
    to avoid noise in the log.

    ``actor.email`` is snapshotted so the row stays readable if the user is
    later renamed or deleted. ``actor`` may be ``None`` for machine-driven
    events (e.g. retention expiry).

    If blocking=True, audit log write failure causes the caller to fail (to
    prevent actions without logging an audit event).

    If blocking=False, audit log write failure doesn't block the caller's
    action (best effort). Write failure still logged/DB TX rolled back.

    If commit=True (default) the row is committed immediately.
    If commit=False the row is only added+flushed into the caller's open
    transaction & the caller is responsible for committing.
    """
    from common.database.postgres_models import AuditLog

    actor_id = actor.id if actor is not None else None
    actor_email = actor.email if actor is not None else None

    if event_type == AuditEventType.VIEW:
        existing = (
            await session.exec(
                select(AuditLog)
                .where(
                    AuditLog.actor_user_id == actor_id,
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
        actor_user_id=actor_id,
        event_type=event_type,
        event_metadata={
            **(metadata or {}),
            **({"actor_email": actor_email} if actor_email is not None else {}),
            "access_basis": str(access_basis),
        },
    )
    session.add(entry)
    if not commit:
        await session.flush()
        return entry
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


async def log_and_delete(
    session: AsyncSession,
    resource: Any,
    *,
    actor: "User | None",
    event_type: AuditEventType,
    access_basis: AccessBasis,
    org_id: UUID | None = None,
    resource_type: "ResourceType | None" = None,
    resource_id: UUID | None = None,
    resource_owner_user_id: UUID | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Stage an audit event and delete ``resource`` in a transaction."""
    await record_audit_event(
        session,
        actor=actor,
        event_type=event_type,
        access_basis=access_basis,
        org_id=org_id,
        resource_type=resource_type,
        resource_id=resource_id,
        resource_owner_user_id=resource_owner_user_id,
        metadata=metadata,
        commit=False,
    )
    await session.delete(resource)


async def active_access_grant(
    session: AsyncSession,
    *,
    actor_id: UUID,
    transcription_id: UUID,
    action: str,
) -> "AuditLog | None":
    """The actor's most recent, still-active exceptional-access grant for a
    transcription + action, or ``None``.
    """
    from common.database.postgres_models import AuditLog

    return (
        await session.exec(
            select(AuditLog)
            .where(
                col(AuditLog.event_type) == AuditEventType.EXCEPTIONAL_ACCESS_GRANT,
                AuditLog.actor_user_id == actor_id,
                AuditLog.event_metadata["transcription_id"].astext == str(transcription_id),
                AuditLog.event_metadata["exceptional_access_grant_action"].astext == action,
                col(AuditLog.created_datetime) >= now() - AUDIT_GRANT_TTL,
            )
            .order_by(col(AuditLog.created_datetime).desc())
            .limit(1)
        )
    ).first()


async def record_access_grant(
    session: AsyncSession,
    *,
    actor: "User",
    transcription_id: UUID,
    action: str,
    reason: str,
    org_id: UUID | None = None,
    resource_owner_user_id: UUID | None = None,
) -> "AuditLog | None":
    """Write an ``exceptional_access_grant`` audit row recording that ``actor``
    justified privileged access to ``transcription_id``.
    """
    from common.database.postgres_models import ResourceType

    return await record_audit_event(
        session,
        actor=actor,
        event_type=AuditEventType.EXCEPTIONAL_ACCESS_GRANT,
        access_basis=AccessBasis.ANY,
        org_id=org_id,
        resource_type=ResourceType.TRANSCRIPTION,
        resource_id=transcription_id,
        resource_owner_user_id=resource_owner_user_id,
        metadata={
            "transcription_id": str(transcription_id),
            "reason": reason,
            "exceptional_access_grant_action": action,
        },
        blocking=True,
    )
