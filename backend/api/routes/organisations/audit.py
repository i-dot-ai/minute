import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from backend.api.dependencies import SQLSessionDep, UserDep, require_permission
from backend.api.dependencies.authorization import authorize_resource
from backend.api.repositories.audit import page_audit_log
from common.audit import active_access_grant, record_access_grant
from common.authz import AccessBasis, Action
from common.database.postgres_models import AuditLog, Permission, ResourceType, Transcription
from common.types import AuditAccessGrantRequest, PaginatedAuditLogResponse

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


@org_audit_router.post(
    "/organisations/{org_id}/audit-access-grants",
    status_code=204,
    operation_id="create_audit_access_grant",
)
async def create_audit_access_grant(
    org_id: uuid.UUID,
    body: AuditAccessGrantRequest,
    session: SQLSessionDep,
    user: UserDep,
) -> Response:
    """Record a justification for exceptional (admin) access to a transcription."""
    if body.scope.type != ResourceType.TRANSCRIPTION:
        raise HTTPException(status_code=422, detail="Only transcription-scoped grants are supported.")
    try:
        action = Action(body.scope.action)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Unknown action.") from exc

    reason = body.reason.strip()
    if not reason:
        raise HTTPException(status_code=422, detail="A reason is required.")

    transcription = await session.get(Transcription, body.scope.id)

    if transcription is not None and transcription.org_id != org_id:
        raise HTTPException(status_code=404, detail="Not found")

    _, ownership, basis = await authorize_resource(session, user.id, transcription, action)

    if basis != AccessBasis.ANY:
        raise HTTPException(status_code=404, detail="Not found")

    existing = await active_access_grant(session, actor_id=user.id, transcription_id=body.scope.id, action=action.value)
    if existing is None:
        await record_access_grant(
            session,
            actor=user,
            transcription_id=body.scope.id,
            action=action.value,
            reason=reason,
            org_id=ownership.org_id,
            resource_owner_user_id=ownership.created_by_user_id,
        )

    return Response(status_code=204)
