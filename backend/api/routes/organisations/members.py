"""Organisation membership and role management."""

import logging
import math
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlmodel import col, select

from backend.api.dependencies import SQLSessionDep, require_permission
from backend.api.dependencies.audit import record_membership_audit_event
from common.audit import AuditEventType
from common.authz import RoleName
from common.database.postgres_models import (
    Membership,
    Organisation,
    Permission,
    User,
)
from common.types import (
    AddOrgMemberRequest,
    AddRolesRequest,
    AssignableRolesResponse,
    OrgMember,
    OrgMemberListFilter,
    OrgMembersResponse,
    PaginatedOrgMembersResponse,
    SearchHighlight,
)

members_router = APIRouter(tags=["Organisations"])

logger = logging.getLogger(__name__)

# Roles that are never assignable within an org (global/personal contexts).
_NON_ORG_ROLES = frozenset({RoleName.PERSONAL_DEFAULT, RoleName.SERVICE_OWNER})


async def _members_response(session: SQLSessionDep, org_id: UUID) -> OrgMembersResponse:
    """List an org's members with their roles (role-less members included)."""
    rows = (
        await session.exec(
            select(
                Membership.user_id,
                User.email,
                Membership.is_active,
                Membership.roles,
            )
            .join(User, User.id == Membership.user_id)
            .where(Membership.org_id == org_id)
        )
    ).all()

    members = [
        OrgMember(user_id=row.user_id, email=row.email, is_active=row.is_active, roles=list(row.roles)) for row in rows
    ]

    return OrgMembersResponse(org_id=org_id, members=members)


def _validate_roles(names: list[RoleName]) -> list[RoleName]:
    """De-duplicate requested role names, raising 404 if any are unknown.

    Names arriving via the request models are already coerced to ``RoleName`` by
    pydantic, so an unknown name would have been rejected as a 422 earlier; this
    keeps the de-dup and a defensive guard for direct callers.
    """
    unique = list(dict.fromkeys(names))
    missing = [name for name in unique if name not in set(RoleName)]
    if missing:
        raise HTTPException(status_code=404, detail=f"Unknown role(s): {sorted(missing)}")
    return unique


async def _active_admin_count(session: SQLSessionDep, org_id: UUID) -> int:
    """Number of active memberships in the org holding permissions_admin."""
    return (
        await session.exec(
            select(func.count())
            .select_from(Membership)
            .where(
                Membership.org_id == org_id,
                Membership.is_active.is_(True),  # type: ignore[attr-defined]
                col(Membership.roles).contains([RoleName.PERMISSIONS_ADMIN]),
            )
        )
    ).one()


async def _get_active_membership(session: SQLSessionDep, org_id: UUID, user_id: UUID) -> Membership:
    membership = (
        await session.exec(
            select(Membership).where(
                Membership.org_id == org_id,
                Membership.user_id == user_id,
                Membership.is_active.is_(True),  # type: ignore[attr-defined]
            )
        )
    ).first()
    if membership is None:
        raise HTTPException(status_code=404, detail="Not found")
    return membership


async def _get_org_or_404(session: SQLSessionDep, org_id: UUID) -> Organisation:
    org = (await session.exec(select(Organisation).where(Organisation.id == org_id))).first()
    if org is None:
        raise HTTPException(status_code=404, detail="Not found")
    return org


async def _get_member_user(session: SQLSessionDep, user_id: UUID) -> User:
    """The target user of a membership change, for audit snapshotting."""
    user = (await session.exec(select(User).where(User.id == user_id))).first()
    if user is None:
        raise HTTPException(status_code=404, detail="Not found")
    return user


def _add_roles(membership: Membership, roles: list[RoleName]) -> list[RoleName]:
    """Grant roles to a membership, skipping any it already holds.

    Reassigns the list so SQLAlchemy detects the JSONB change.
    """
    merged = list(membership.roles)
    added: list[RoleName] = []
    for role in roles:
        if role not in merged:
            merged.append(role)
            added.append(role)
    membership.roles = merged
    return added


@members_router.get(
    "/organisations/{org_id}/members",
    response_model=PaginatedOrgMembersResponse,
    dependencies=[Depends(require_permission(Permission.MEMBERSHIP_MANAGE))],
)
async def list_org_members(
    org_id: UUID,
    session: SQLSessionDep,
    page: Annotated[int, Query(ge=1, description="Page number (starts from 1)")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="Number of items per page")] = 20,
    filter_by: Annotated[OrgMemberListFilter | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=100, description="Match against member email")] = None,
) -> PaginatedOrgMembersResponse:
    """List the members of an organisation, paginated.

    Only active members are returned; ordering is by email so pages are
    deterministic.
    """
    filters = [
        Membership.org_id == org_id,
        Membership.is_active.is_(True),  # type: ignore[attr-defined]
    ]
    if filter_by == OrgMemberListFilter.ADMINS:
        filters.append(col(Membership.roles).contains([RoleName.PERMISSIONS_ADMIN]))
    search_term = search.strip() if search else None
    if search_term:
        escaped = search_term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        filters.append(col(User.email).ilike(f"%{escaped}%"))

    count_statement = (
        select(func.count()).select_from(Membership).join(User, User.id == Membership.user_id).where(*filters)
    )
    statement = (
        select(
            Membership.user_id,
            User.email,
            Membership.is_active,
            Membership.roles,
        )
        .join(User, User.id == Membership.user_id)
        .where(*filters)
        .order_by(func.lower(User.email))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    total_count = (await session.exec(count_statement)).one()
    rows = (await session.exec(statement)).all()

    members = []
    for row in rows:
        email_match = None
        if search_term:
            # Highlight the same term the SQL filter matched on.
            idx = row.email.lower().find(search_term.lower())
            if idx >= 0:
                email_match = SearchHighlight(start=idx, end=idx + len(search_term))
        members.append(
            OrgMember(
                user_id=row.user_id,
                email=row.email,
                is_active=row.is_active,
                roles=list(row.roles),
                email_match=email_match,
            )
        )

    return PaginatedOrgMembersResponse(
        org_id=org_id,
        members=members,
        total_count=total_count,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total_count / page_size) or 1,
    )


@members_router.get(
    "/organisations/{org_id}/assignable-roles",
    response_model=AssignableRolesResponse,
    dependencies=[Depends(require_permission(Permission.MEMBERSHIP_MANAGE))],
)
async def list_assignable_roles(org_id: UUID, session: SQLSessionDep) -> AssignableRolesResponse:  # noqa: ARG001
    """Role names a permissions admin may grant to members within an org."""
    names = sorted(role for role in RoleName if role not in _NON_ORG_ROLES)
    return AssignableRolesResponse(roles=names)


@members_router.post(
    "/organisations/{org_id}/members",
    response_model=OrgMembersResponse,
    status_code=201,
)
async def add_org_member(
    org_id: UUID,
    data: AddOrgMemberRequest,
    session: SQLSessionDep,
    actor: Annotated[User, Depends(require_permission(Permission.MEMBERSHIP_MANAGE))],
) -> OrgMembersResponse:
    """Add a user to an org by email, with optional initial roles."""
    email = data.email.strip().lower()
    if not email:
        raise HTTPException(status_code=400, detail="Email cannot be blank")

    roles = _validate_roles(data.roles) if data.roles else []

    user = (await session.exec(select(User).where(func.lower(User.email) == email))).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    org = await _get_org_or_404(session, org_id)

    membership = (
        await session.exec(select(Membership).where(Membership.org_id == org_id, Membership.user_id == user.id))
    ).first()
    if membership is None:
        membership = Membership(user_id=user.id, org_id=org_id, is_active=True)
        session.add(membership)
        await session.flush()
    else:
        membership.is_active = True

    _add_roles(membership, roles)

    await record_membership_audit_event(
        session,
        actor=actor,
        org=org,
        membership=membership,
        member=user,
        event_type=AuditEventType.CREATE,
        changed_roles=[str(r) for r in roles] or None,
        role_action="granted" if roles else None,
    )

    await session.commit()
    logger.info("Added member to organisation {org_id}", extra={"org_id": str(org_id)})
    return await _members_response(session, org_id)


@members_router.post(
    "/organisations/{org_id}/members/{user_id}/roles",
    response_model=OrgMembersResponse,
)
async def add_member_roles(
    org_id: UUID,
    user_id: UUID,
    data: AddRolesRequest,
    session: SQLSessionDep,
    actor: Annotated[User, Depends(require_permission(Permission.MEMBERSHIP_MANAGE))],
) -> OrgMembersResponse:
    """Grant one or more roles to an active member."""
    membership = await _get_active_membership(session, org_id, user_id)
    roles = _validate_roles(data.roles)
    added = _add_roles(membership, roles)

    if added:
        org = await _get_org_or_404(session, org_id)
        member = await _get_member_user(session, user_id)
        await record_membership_audit_event(
            session,
            actor=actor,
            org=org,
            membership=membership,
            member=member,
            event_type=AuditEventType.EDIT,
            changed_roles=[str(r) for r in added],
            role_action="granted",
        )
        await session.commit()
    logger.info("Granted roles in organisation {org_id}", extra={"org_id": str(org_id)})
    return await _members_response(session, org_id)


@members_router.delete(
    "/organisations/{org_id}/members/{user_id}/roles/{role_name}",
    response_model=OrgMembersResponse,
)
async def remove_member_role(
    org_id: UUID,
    user_id: UUID,
    role_name: str,
    session: SQLSessionDep,
    actor: Annotated[User, Depends(require_permission(Permission.MEMBERSHIP_MANAGE))],
) -> OrgMembersResponse:
    """Revoke a single role from an active member.

    Refuses (409) to remove the last active permissions_admin's admin role.
    """
    membership = await _get_active_membership(session, org_id, user_id)

    if role_name not in membership.roles:
        raise HTTPException(status_code=404, detail="Not found")

    if role_name == RoleName.PERMISSIONS_ADMIN and await _active_admin_count(session, org_id) <= 1:
        raise HTTPException(status_code=409, detail="Cannot remove the last permissions admin")

    membership.roles = [role for role in membership.roles if role != role_name]

    org = await _get_org_or_404(session, org_id)
    member = await _get_member_user(session, user_id)
    await record_membership_audit_event(
        session,
        actor=actor,
        org=org,
        membership=membership,
        member=member,
        event_type=AuditEventType.EDIT,
        changed_roles=[role_name],
        role_action="removed",
    )
    await session.commit()
    logger.info("Removed role in organisation {org_id}", extra={"org_id": str(org_id)})
    return await _members_response(session, org_id)


@members_router.delete(
    "/organisations/{org_id}/members/{user_id}",
    response_model=OrgMembersResponse,
)
async def remove_org_member(
    org_id: UUID,
    user_id: UUID,
    session: SQLSessionDep,
    actor: Annotated[User, Depends(require_permission(Permission.MEMBERSHIP_MANAGE))],
) -> OrgMembersResponse:
    """Remove a member from an org.

    Refuses (409) to remove the last active permissions_admin.
    """
    membership = await _get_active_membership(session, org_id, user_id)

    is_admin = RoleName.PERMISSIONS_ADMIN in membership.roles
    if is_admin and await _active_admin_count(session, org_id) <= 1:
        raise HTTPException(status_code=409, detail="Cannot remove the last permissions admin")

    membership.is_active = False

    org = await _get_org_or_404(session, org_id)
    member = await _get_member_user(session, user_id)
    await record_membership_audit_event(
        session,
        actor=actor,
        org=org,
        membership=membership,
        member=member,
        event_type=AuditEventType.DELETE,
    )
    await session.commit()
    logger.info("Removed member from organisation {org_id}", extra={"org_id": str(org_id)})
    return await _members_response(session, org_id)
