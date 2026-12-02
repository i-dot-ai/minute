import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlmodel import col, func, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.api.dependencies import SQLSessionDep, require_permission
from backend.api.routes.audit import audit_entry_from_row, paginate
from common.database.postgres_models import AuditLog, Minute, MinuteVersion, Permission, Recording, Transcription
from common.types import PaginatedAuditLogResponse

org_audit_router = APIRouter(tags=["Organisations"])


async def _org_owned_resource_ids(session: AsyncSession, org_id: uuid.UUID) -> list[uuid.UUID]:
    """Every resource id for content the org currently owns."""

    transcription_ids = list((await session.exec(select(Transcription.id).where(Transcription.org_id == org_id))).all())
    recording_ids = list((await session.exec(select(Recording.id).where(Recording.org_id == org_id))).all())
    minute_ids: list[uuid.UUID] = []
    version_ids: list[uuid.UUID] = []
    if transcription_ids:
        minute_ids = list(
            (await session.exec(select(Minute.id).where(col(Minute.transcription_id).in_(transcription_ids)))).all()
        )
    if minute_ids:
        version_ids = list(
            (await session.exec(select(MinuteVersion.id).where(col(MinuteVersion.minute_id).in_(minute_ids)))).all()
        )
    return [*transcription_ids, *recording_ids, *minute_ids, *version_ids]


@org_audit_router.get(
    "/organisations/{org_id}/audit-log",
    response_model=PaginatedAuditLogResponse,
    dependencies=[Depends(require_permission(Permission.AUDITLOG_VIEW_ANY))],
)
async def list_org_audit_log(
    org_id: uuid.UUID,
    session: SQLSessionDep,
    page: Annotated[int, Query(ge=1, description="Page number (starts from 1)")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="Number of items per page")] = 20,
) -> PaginatedAuditLogResponse:
    """Paginated audit log for everything in an org, newest first."""
    owned_resource_ids = await _org_owned_resource_ids(session, org_id)
    # Rows explicitly tagged with this org, OR rows for content the org currently
    # owns (catches moved content whose stored org_id predates the move).
    terms = [AuditLog.org_id == org_id]
    if owned_resource_ids:
        terms.append(col(AuditLog.resource_id).in_(owned_resource_ids))
    predicate = or_(*terms)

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
