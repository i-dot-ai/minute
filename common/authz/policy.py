from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from .data import AccessBasis, Permission


@dataclass(frozen=True)
class ResourceOwnership:
    org_id: UUID | None
    created_by_user_id: UUID | None


@dataclass(frozen=True)
class _ActionScopes:
    own: Permission
    any_: Permission | None = None


class Action(StrEnum):
    CREATE = "create"
    READ = "read"
    EDIT = "edit"
    DELETE = "delete"
    EXPORT = "export"
    AUDIT_VIEW = "audit_view"


_ACTION_SCOPES: dict[Action, _ActionScopes] = {
    Action.CREATE: _ActionScopes(own=Permission.FILE_CREATE),
    Action.READ: _ActionScopes(own=Permission.FILE_READ_OWN, any_=Permission.FILE_READ_ANY),
    Action.EDIT: _ActionScopes(own=Permission.FILE_EDIT_OWN),
    Action.DELETE: _ActionScopes(own=Permission.FILE_DELETE_OWN),
    Action.EXPORT: _ActionScopes(own=Permission.FILE_EXPORT_OWN),
    Action.AUDIT_VIEW: _ActionScopes(own=Permission.AUDITLOG_VIEW_OWN, any_=Permission.AUDITLOG_VIEW_ANY),
}


def authorize_basis(
    user_id: UUID,
    context_perms: frozenset[Permission],
    action: Action,
    resource: ResourceOwnership,
) -> AccessBasis | None:
    """How ``user_id`` is authorised for ``action`` on ``resource``, or ``None``."""
    scopes = _ACTION_SCOPES[action]

    has_own = scopes.own in context_perms and resource.created_by_user_id == user_id
    if has_own:
        return AccessBasis.OWN

    has_any = scopes.any_ is not None and scopes.any_ in context_perms
    if has_any:
        return AccessBasis.ANY

    return None


def can(
    user_id: UUID,
    context_perms: frozenset[Permission],
    action: Action,
    resource: ResourceOwnership,
) -> bool:
    """Whether the user may perform ``action`` on ``resource``."""
    return authorize_basis(user_id, context_perms, action, resource) is not None
