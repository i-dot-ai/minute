import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from backend.api.dependencies import SQLSessionDep, require_permission
from backend.api.repositories.audit import page_audit_log
from common.database.postgres_models import AuditLog, Permission
from common.types import PaginatedAuditLogResponse

org_audit_router = APIRouter(tags=["Organisations"])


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
    """Paginated audit log for an org, newest first."""
    predicate = AuditLog.org_id == org_id
    return await page_audit_log(session, predicate, page, page_size)
