"""Resource-level authorization helpers for content routes."""

from typing import TypeVar
from uuid import UUID

from fastapi import HTTPException
from sqlmodel.ext.asyncio.session import AsyncSession

from common.audit import AuditEventType, active_access_grant, record_audit_event
from common.authz import AccessBasis, Action, ResourceOwnership, authorize_basis, context_permissions
from common.database.postgres_models import Minute, MinuteVersion, Recording, ResourceType, Transcription, User

_AuthzResource = TypeVar("_AuthzResource", Transcription, Recording, Minute, MinuteVersion)


def _resolve_ownership(resource: _AuthzResource) -> ResourceOwnership | None:
    """Resolve the ``ResourceOwnership`` for ``resource``, dispatching on its type.

    Transcription & Recording carry ownership directly. Minute and MinuteVersion
    inherit it from the parent Transcription.
    """
    if isinstance(resource, Minute | MinuteVersion):
        minute = resource if isinstance(resource, Minute) else resource.minute
        transcription = minute.transcription if minute is not None else None
        if transcription is None:
            return None
        return ResourceOwnership(org_id=transcription.org_id, created_by_user_id=transcription.user_id)
    return ResourceOwnership(org_id=resource.org_id, created_by_user_id=resource.user_id)


def _resolve_transcription_id(resource: _AuthzResource) -> UUID | None:
    """The id of the transcription ``resource`` belongs to."""
    if isinstance(resource, Transcription):
        return resource.id
    if isinstance(resource, Recording):
        return resource.transcription_id
    minute = resource if isinstance(resource, Minute) else resource.minute
    return minute.transcription_id if minute is not None else None


async def authorize_resource(
    session: AsyncSession,
    user_id: UUID,
    resource: _AuthzResource | None,
    action: Action,
) -> tuple[_AuthzResource, ResourceOwnership, AccessBasis]:
    """Shared authorization gate for the content routes.

    Raises 404 if the resource is missing, its ownership can't be resolved, or
    the actor isn't authorised. On success returns the resource together with
    its resolved ownership and its AccessBasis.
    """
    if resource is None:
        raise HTTPException(status_code=404, detail="Not found")

    ownership = _resolve_ownership(resource)
    if ownership is None:
        raise HTTPException(status_code=404, detail="Not found")

    perms = await context_permissions(session, user_id, ownership.org_id)
    basis = authorize_basis(user_id, perms, action, ownership)
    if basis is None:
        raise HTTPException(status_code=404, detail="Not found")

    return resource, ownership, basis


def _audit_reason_required(transcription_id: UUID | None, org_id: UUID | None, action: Action) -> HTTPException:
    """The 403 returned when privileged (ANY) access needs a justification.

    The ``scope`` lets the client key the reason prompt (and the subsequent
    grant POST) by transcription + action, so a child route whose own path
    carries no transcription id still prompts under the parent transcription.
    ``org_id`` tells the client which org to POST the grant under.
    """
    return HTTPException(
        status_code=403,
        detail={
            "code": "audit_reason_required",
            "message": "This content belongs to another user, you must provide a justification to view it.",
            "scope": {
                "type": ResourceType.TRANSCRIPTION.value,
                "id": str(transcription_id) if transcription_id is not None else None,
                "org_id": str(org_id) if org_id is not None else None,
                "action": action.value,
            },
        },
    )


async def authorize_resource_audited(
    session: AsyncSession,
    actor: User,
    resource: _AuthzResource | None,
    action: Action,
    *,
    event_type: AuditEventType,
) -> _AuthzResource:
    """Authorize ``actor`` for ``action``, then write an audit record.

    For privileged (ANY) access the actor must hold an active
    exceptional-access grant for the resource's transcription (established via
    ``POST /audit-access-grants``). Without one this raises a 403.
    """
    resource, ownership, basis = await authorize_resource(session, actor.id, resource, action)
    transcription_id = _resolve_transcription_id(resource)
    metadata: dict = {}
    if transcription_id is not None:
        metadata["transcription_id"] = str(transcription_id)

    if basis == AccessBasis.ANY:
        grant = (
            await active_access_grant(
                session, actor_id=actor.id, transcription_id=transcription_id, action=action.value
            )
            if transcription_id is not None
            else None
        )
        if grant is None:
            raise _audit_reason_required(transcription_id, ownership.org_id, action)
        metadata["reason"] = grant.event_metadata.get("reason")

    await record_audit_event(
        session,
        actor=actor,
        event_type=event_type,
        access_basis=basis,
        org_id=ownership.org_id,
        resource_type=ResourceType(type(resource).__tablename__),
        resource_id=resource.id,
        resource_owner_user_id=ownership.created_by_user_id,
        metadata=metadata or None,
        blocking=True,
    )

    return resource
