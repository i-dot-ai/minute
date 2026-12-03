import math
from collections.abc import Sequence

from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from common.database.postgres_models import AuditLog
from common.types import AuditLogEntry, PaginatedAuditLogResponse


def audit_entry_from_row(row: AuditLog) -> AuditLogEntry:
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
            select(AuditLog)
            .where(predicate)
            .order_by(col(AuditLog.created_datetime).desc())
            .offset(offset)
            .limit(page_size)
        )
    ).all()
    return paginate([audit_entry_from_row(row) for row in rows], total_count, page, page_size)
