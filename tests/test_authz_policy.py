"""Unit tests for the own-vs-any resource rule in ``common.authz.policy``.

DB-free: the context gate (active membership) is covered by the resolver tests,
so here the context permission set is passed directly to ``can``.
"""

import uuid

from common.authz import AccessBasis, Action, ResourceOwnership, authorize_basis, can
from common.database.postgres_models import Permission

ME = uuid.uuid4()
OTHER = uuid.uuid4()
ORG = uuid.uuid4()

# A plain member's baseline permission set within a context.
MEMBER_SET = frozenset(
    {
        Permission.FILE_CREATE,
        Permission.FILE_READ_OWN,
        Permission.FILE_EDIT_OWN,
        Permission.FILE_DELETE_OWN,
        Permission.FILE_EXPORT_OWN,
        Permission.AUDITLOG_VIEW_OWN,
    }
)

FILE_ADMIN_SET = MEMBER_SET | {Permission.FILE_READ_ANY, Permission.AUDITLOG_VIEW_ANY}


def test_member_can_act_on_own_content():
    resource = ResourceOwnership(org_id=ORG, created_by_user_id=ME)
    assert can(ME, MEMBER_SET, Action.READ, resource)
    assert can(ME, MEMBER_SET, Action.EDIT, resource)
    assert can(ME, MEMBER_SET, Action.DELETE, resource)
    assert can(ME, MEMBER_SET, Action.EXPORT, resource)


def test_member_cannot_act_on_others_content():
    resource = ResourceOwnership(org_id=ORG, created_by_user_id=OTHER)
    assert not can(ME, MEMBER_SET, Action.READ, resource)
    assert not can(ME, MEMBER_SET, Action.EDIT, resource)
    assert not can(ME, MEMBER_SET, Action.DELETE, resource)
    assert not can(ME, MEMBER_SET, Action.EXPORT, resource)


def test_file_admin_can_read_but_not_edit_others_content():
    others = ResourceOwnership(org_id=ORG, created_by_user_id=OTHER)
    # read.any grants read over others' content...
    assert can(ME, FILE_ADMIN_SET, Action.READ, others)
    # ...but there is deliberately no edit.any / delete.any / export.any.
    assert not can(ME, FILE_ADMIN_SET, Action.EDIT, others)
    assert not can(ME, FILE_ADMIN_SET, Action.DELETE, others)
    assert not can(ME, FILE_ADMIN_SET, Action.EXPORT, others)


def test_file_admin_retains_own_rights():
    own = ResourceOwnership(org_id=ORG, created_by_user_id=ME)
    assert can(ME, FILE_ADMIN_SET, Action.EDIT, own)
    assert can(ME, FILE_ADMIN_SET, Action.DELETE, own)


def test_empty_context_set_denies_everything():
    # Non-member / leaver: context_permissions returned an empty set.
    own = ResourceOwnership(org_id=ORG, created_by_user_id=ME)
    assert not can(ME, frozenset(), Action.READ, own)
    assert not can(ME, frozenset(), Action.EDIT, own)
    assert not can(ME, frozenset(), Action.DELETE, own)


def test_personal_content_own_rule_uses_creator():
    # Personal context (org_id None): personal_default is own-scoped, so only the
    # creator can act. A null creator (orphaned legacy row) is nobody's own.
    mine = ResourceOwnership(org_id=None, created_by_user_id=ME)
    not_mine = ResourceOwnership(org_id=None, created_by_user_id=OTHER)
    orphan = ResourceOwnership(org_id=None, created_by_user_id=None)
    assert can(ME, MEMBER_SET, Action.READ, mine)
    assert not can(ME, MEMBER_SET, Action.READ, not_mine)
    assert not can(ME, MEMBER_SET, Action.READ, orphan)


def test_authorize_basis_reports_own_any_or_none():
    own = ResourceOwnership(org_id=ORG, created_by_user_id=ME)
    others = ResourceOwnership(org_id=ORG, created_by_user_id=OTHER)
    # Owner reading own content -> OWN.
    assert authorize_basis(ME, MEMBER_SET, Action.READ, own) == AccessBasis.OWN
    # File admin reading someone else's content -> ANY (the reason-gated case).
    assert authorize_basis(ME, FILE_ADMIN_SET, Action.READ, others) == AccessBasis.ANY
    # Denied -> None.
    assert authorize_basis(ME, MEMBER_SET, Action.READ, others) is None
    assert authorize_basis(ME, frozenset(), Action.READ, own) is None


def test_authorize_basis_prefers_own_over_any():
    # An actor who is BOTH the owner and a file admin is treated as OWN, so they
    # never have to supply a reason for their own content.
    own = ResourceOwnership(org_id=ORG, created_by_user_id=ME)
    assert authorize_basis(ME, FILE_ADMIN_SET, Action.READ, own) == AccessBasis.OWN


def test_audit_view_uses_dedicated_auditlog_permissions():
    own = ResourceOwnership(org_id=ORG, created_by_user_id=ME)
    others = ResourceOwnership(org_id=ORG, created_by_user_id=OTHER)
    # Member can view the audit log for their own content (auditlog.view.own)...
    assert can(ME, MEMBER_SET, Action.AUDIT_VIEW, own)
    # ...but not for others' (no auditlog.view.any).
    assert not can(ME, MEMBER_SET, Action.AUDIT_VIEW, others)
    # File admin can view any audit log via auditlog.view.any.
    assert can(ME, FILE_ADMIN_SET, Action.AUDIT_VIEW, others)
    assert authorize_basis(ME, FILE_ADMIN_SET, Action.AUDIT_VIEW, others) == AccessBasis.ANY


def test_audit_view_requires_the_auditlog_permission_not_file_read():
    # Holding file read permissions but not the audit-log permission must not
    # grant audit-log access.
    file_only = frozenset({Permission.FILE_READ_OWN, Permission.FILE_READ_ANY})
    own = ResourceOwnership(org_id=ORG, created_by_user_id=ME)
    others = ResourceOwnership(org_id=ORG, created_by_user_id=OTHER)
    assert not can(ME, file_only, Action.AUDIT_VIEW, own)
    assert not can(ME, file_only, Action.AUDIT_VIEW, others)
