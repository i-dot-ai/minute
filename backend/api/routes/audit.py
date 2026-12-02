import math
import uuid
from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Query
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.api.dependencies import SQLSessionDep, UserDep
from backend.api.dependencies.authorization import authorize_resource
from common.authz import Action
from common.database.postgres_models import AuditLog, Minute, MinuteVersion, Recording, Transcription
from common.types import AuditLogEntry, PaginatedAuditLogResponse

audit_router = APIRouter(tags=["Audit"])


def audit_entry_from_row(row: AuditLog) -> AuditLogEntry:
    """Map an ``AuditLog`` row to its API representation."""
    return AuditLogEntry(
        id=row.id,
        created_datetime=row.created_datetime,
        org_id=row.org_id,
        actor_user_id=row.actor_user_id,
        actor_email=row.actor_email,
        event_type=row.event_type,
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        subject_user_id=row.subject_user_id,
        access_basis=row.access_basis,
        metadata=row.event_metadata,
    )


def paginate(items: Sequence[AuditLogEntry], total_count: int, page: int, page_size: int) -> PaginatedAuditLogResponse:
    total_pages = math.ceil(total_count / page_size) or 1
    return PaginatedAuditLogResponse(
        items=list(items), total_count=total_count, page=page, page_size=page_size, total_pages=total_pages
    )


async def _transcription_resource_ids(session: AsyncSession, transcription_id: uuid.UUID) -> list[uuid.UUID]:
    """Every resource id whose audit events belong to this transcription."""
    recording_ids = (
        await session.exec(select(Recording.id).where(Recording.transcription_id == transcription_id))
    ).all()
    minute_ids = (await session.exec(select(Minute.id).where(Minute.transcription_id == transcription_id))).all()
    version_ids: list[uuid.UUID] = []
    if minute_ids:
        version_ids = list(
            (await session.exec(select(MinuteVersion.id).where(col(MinuteVersion.minute_id).in_(minute_ids)))).all()
        )
    return [transcription_id, *recording_ids, *minute_ids, *version_ids]


@audit_router.get("/transcriptions/{transcription_id}/audit-log", response_model=PaginatedAuditLogResponse)
async def list_transcription_audit_log(
    transcription_id: uuid.UUID,
    session: SQLSessionDep,
    user: UserDep,
    page: Annotated[int, Query(ge=1, description="Page number (starts from 1)")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="Number of items per page")] = 20,
) -> PaginatedAuditLogResponse:
    """Paginated audit log for a transcription and its child resources, newest first."""
    transcription_row = await session.get(Transcription, transcription_id)
    await authorize_resource(session, user.id, transcription_row, Action.AUDIT_VIEW)

    resource_ids = await _transcription_resource_ids(session, transcription_id)
    predicate = col(AuditLog.resource_id).in_(resource_ids)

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
