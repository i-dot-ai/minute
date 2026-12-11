import math
from collections.abc import Sequence

from sqlalchemy import cast
from sqlalchemy.types import Text
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from common.database.postgres_models import AuditLog, Transcription, User
from common.types import AuditLogEntry, PaginatedAuditLogResponse


def audit_entry_from_row(
    row: AuditLog,
    *,
    actor_display_name: str | None = None,
    transcription_title: str | None = None,
) -> AuditLogEntry:
    """Map an ``AuditLog`` row to its API representation."""
    return AuditLogEntry(
        id=row.id,
        created_datetime=row.created_datetime,
        org_id=row.org_id,
        actor_user_id=row.actor_user_id,
        event_type=row.event_type,
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        resource_owner_user_id=row.resource_owner_user_id,
        metadata=row.event_metadata,
        actor_display_name=actor_display_name,
        transcription_title=transcription_title,
    )


def paginate(items: Sequence[AuditLogEntry], total_count: int, page: int, page_size: int) -> PaginatedAuditLogResponse:
    total_pages = math.ceil(total_count / page_size) or 1
    return PaginatedAuditLogResponse(
        items=list(items), total_count=total_count, page=page, page_size=page_size, total_pages=total_pages
    )


async def page_audit_log(session: AsyncSession, predicate, page: int, page_size: int) -> PaginatedAuditLogResponse:
    """Count, fetch and paginate audit rows matching ``predicate``, newest first."""
    offset = (page - 1) * page_size
    total_count = (await session.exec(select(func.count(col(AuditLog.id))).where(predicate))).one()

    rows = (
        await session.exec(
            select(AuditLog, User.display_name, Transcription.title)
            .outerjoin(User, col(User.id) == AuditLog.actor_user_id)
            .outerjoin(
                Transcription,
                cast(col(Transcription.id), Text) == AuditLog.event_metadata["transcription_id"].astext,
            )
            .where(predicate)
            .order_by(col(AuditLog.created_datetime).desc())
            .offset(offset)
            .limit(page_size)
        )
    ).all()

    items = [
        audit_entry_from_row(row, actor_display_name=display_name, transcription_title=title)
        for row, display_name, title in rows
    ]
    return paginate(items, total_count, page, page_size)
