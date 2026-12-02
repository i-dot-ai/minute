"""Resource-level authorization helpers for content routes."""

from typing import Annotated, TypeVar
from uuid import UUID

from fastapi import Header, HTTPException
from sqlmodel.ext.asyncio.session import AsyncSession

from common.audit import AuditEventType, record_audit_event
from common.authz import AccessBasis, Action, ResourceOwnership, authorize_basis, context_permissions
from common.database.postgres_models import Minute, MinuteVersion, Recording, ResourceType, Transcription, User

_AuthzResource = TypeVar("_AuthzResource", Transcription, Recording, Minute, MinuteVersion)

# Reason an admin gives for accessing someone else's content. Sent as
# part of the GET as a header to avoid having to POST to fetch data or
# add the reason in query params which get logged by Sentry/elsewhere.
AccessReasonDep = Annotated[str | None, Header(alias="X-Access-Reason")]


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


async def _authorize(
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


async def authorize_resource(
    session: AsyncSession,
    user_id: UUID,
    resource: _AuthzResource | None,
    action: Action,
) -> _AuthzResource:
    """Return ``resource`` if ``user_id`` may ``action`` it, else raise 404."""
    resource, _, _ = await _authorize(session, user_id, resource, action)
    return resource


async def authorize_resource_audited(
    session: AsyncSession,
    actor: User,
    resource: _AuthzResource | None,
    action: Action,
    *,
    event_type: AuditEventType,
    reason: str | None = None,
) -> _AuthzResource:
    """Authorize ``actor`` for ``action``, then write an audit record."""
    resource, ownership, basis = await _authorize(session, actor.id, resource, action)

    clean_reason = reason.strip() if reason else None
    if basis == AccessBasis.ANY and not clean_reason:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "access_reason_required",
                "message": "A reason is required to access this content.",
            },
        )

    # Group the event with its transcription (survives content deletion) and, for
    # privileged (ANY) access, record the justification.
    metadata: dict = {}
    transcription_id = _resolve_transcription_id(resource)
    if transcription_id is not None:
        metadata["transcription_id"] = str(transcription_id)
    if basis == AccessBasis.ANY:
        metadata["reason"] = clean_reason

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
