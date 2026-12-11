"""Resource-level authorization helpers for content routes."""

from typing import TypeVar
from uuid import UUID

from fastapi import HTTPException
from sqlmodel.ext.asyncio.session import AsyncSession

from common.authz import AccessBasis, Action, ResourceOwnership, authorize_basis, context_permissions
from common.database.postgres_models import Minute, MinuteVersion, Recording, Transcription

AuthzResource = TypeVar("AuthzResource", Transcription, Recording, Minute, MinuteVersion)


def _resolve_ownership(resource: AuthzResource) -> ResourceOwnership | None:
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


async def authorize_resource(
    session: AsyncSession,
    user_id: UUID,
    resource: AuthzResource | None,
    action: Action,
) -> tuple[AuthzResource, ResourceOwnership, AccessBasis]:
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


async def authorize_create(
    session: AsyncSession,
    user_id: UUID,
    *,
    org_id: UUID | None,
) -> tuple[ResourceOwnership, AccessBasis]:
    """Authorization gate for creating new content."""
    ownership = ResourceOwnership(org_id=org_id, created_by_user_id=user_id)
    perms = await context_permissions(session, user_id, org_id)
    basis = authorize_basis(user_id, perms, Action.CREATE, ownership)
    if basis is None:
        raise HTTPException(status_code=404, detail="Not found")

    return ownership, basis
