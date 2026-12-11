"""Audit-logging helpers for content routes."""

from uuid import UUID

from fastapi import HTTPException
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.api.dependencies.authorization import AuthzResource, authorize_resource
from common.audit import AuditEventType, active_access_grant, log_and_delete, record_audit_event
from common.authz import AccessBasis, Action, ResourceOwnership
from common.database.postgres_models import (
    Membership,
    Minute,
    Organisation,
    Recording,
    ResourceType,
    Transcription,
    User,
)


def _resolve_transcription_id(resource: AuthzResource) -> UUID | None:
    """The id of the transcription ``resource`` belongs to."""
    if isinstance(resource, Transcription):
        return resource.id
    if isinstance(resource, Recording):
        return resource.transcription_id
    minute = resource if isinstance(resource, Minute) else resource.minute
    return minute.transcription_id if minute is not None else None


def _resolve_transcription_title(resource: AuthzResource) -> str | None:
    """The title of the transcription ``resource`` belongs to, if resolvable."""
    if isinstance(resource, Transcription):
        return resource.title
    if isinstance(resource, Recording):
        transcription = resource.transcription
        return transcription.title if transcription is not None else None
    minute = resource if isinstance(resource, Minute) else resource.minute
    transcription = minute.transcription if minute is not None else None
    return transcription.title if transcription is not None else None


def _resource_audit_metadata(resource: AuthzResource) -> dict:
    """Audit metadata grouping a resource under its transcription."""
    transcription_id = _resolve_transcription_id(resource)
    metadata: dict = {}
    if transcription_id is not None:
        metadata["transcription_id"] = str(transcription_id)
        title = _resolve_transcription_title(resource)
        if title is not None:
            metadata["transcription_title"] = title
    return metadata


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
    resource: AuthzResource | None,
    action: Action,
    *,
    event_type: AuditEventType,
) -> AuthzResource:
    """Authorize ``actor`` for ``action``, then write an audit record.

    For privileged (ANY) VIEW access the actor must hold an active
    exceptional-access grant for the resource's transcription.
    Any other audited action is logged with its access basis but does
    not require a grant.
    """
    resource, ownership, basis = await authorize_resource(session, actor.id, resource, action)
    transcription_id = _resolve_transcription_id(resource)
    metadata = _resource_audit_metadata(resource)

    if basis == AccessBasis.ANY and event_type == AuditEventType.VIEW:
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


async def delete_resource_audited(
    session: AsyncSession,
    actor: User,
    resource: AuthzResource,
    ownership: ResourceOwnership,
    access_basis: AccessBasis,
) -> None:
    """Log a DELETE audit event for ``resource`` and stage its deletion together.

    Caller authorizes first (``authorize_resource(..., Action.DELETE)``) and passes
    the resolved ownership/basis. The audit write and the delete are staged in one
    transaction and committed atomically by the caller.
    """
    await log_and_delete(
        session,
        resource,
        actor=actor,
        event_type=AuditEventType.DELETE,
        access_basis=access_basis,
        org_id=ownership.org_id,
        resource_type=ResourceType(type(resource).__tablename__),
        resource_id=resource.id,
        resource_owner_user_id=ownership.created_by_user_id,
        metadata=_resource_audit_metadata(resource) or None,
    )


async def edit_resource_audited(
    session: AsyncSession,
    actor: User,
    resource: AuthzResource,
    ownership: ResourceOwnership,
    access_basis: AccessBasis,
    *,
    extra_metadata: dict | None = None,
) -> None:
    """Log an EDIT audit event for ``resource``."""
    metadata = _resource_audit_metadata(resource)
    if extra_metadata:
        metadata.update(extra_metadata)
    await record_audit_event(
        session,
        actor=actor,
        event_type=AuditEventType.EDIT,
        access_basis=access_basis,
        org_id=ownership.org_id,
        resource_type=ResourceType(type(resource).__tablename__),
        resource_id=resource.id,
        resource_owner_user_id=ownership.created_by_user_id,
        metadata=metadata or None,
        commit=False,
    )


async def create_resource_audited(
    session: AsyncSession,
    actor: User,
    resource: AuthzResource,
    ownership: ResourceOwnership,
    access_basis: AccessBasis,
    *,
    extra_metadata: dict | None = None,
) -> None:
    """Log a CREATE audit event for new ``resource``."""
    metadata = _resource_audit_metadata(resource)
    if extra_metadata:
        metadata.update(extra_metadata)
    await record_audit_event(
        session,
        actor=actor,
        event_type=AuditEventType.CREATE,
        access_basis=access_basis,
        org_id=ownership.org_id,
        resource_type=ResourceType(type(resource).__tablename__),
        resource_id=resource.id,
        resource_owner_user_id=ownership.created_by_user_id,
        metadata=metadata or None,
        commit=False,
    )


async def record_org_audit_event(
    session: AsyncSession,
    *,
    actor: User,
    org: Organisation,
    event_type: AuditEventType,
    changed_fields: list[str] | None = None,
    commit: bool = False,
) -> None:
    """Log an organisation-change audit event (create / edit / archive)."""
    metadata: dict = {"org_name": org.name}
    if changed_fields:
        metadata["changed_fields"] = changed_fields
    await record_audit_event(
        session,
        actor=actor,
        event_type=event_type,
        access_basis=AccessBasis.ANY,
        org_id=org.id,
        resource_type=ResourceType.ORGANISATION,
        resource_id=org.id,
        metadata=metadata,
        commit=commit,
    )


async def record_membership_audit_event(
    session: AsyncSession,
    *,
    actor: User,
    org: Organisation,
    membership: Membership,
    member: User,
    event_type: AuditEventType,
    changed_roles: list[str] | None = None,
    role_action: str | None = None,
    commit: bool = False,
) -> None:
    """Log an org-membership-change audit event."""
    metadata: dict = {
        "org_name": org.name,
        "member_email": member.email,
        "member_user_id": str(member.id),
    }
    if changed_roles:
        metadata["changed_roles"] = changed_roles
    if role_action is not None:
        metadata["role_action"] = role_action
    await record_audit_event(
        session,
        actor=actor,
        event_type=event_type,
        access_basis=AccessBasis.ANY,
        org_id=org.id,
        resource_type=ResourceType.MEMBERSHIP,
        resource_id=membership.id,
        metadata=metadata,
        commit=commit,
    )
