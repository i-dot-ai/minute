"""add audit_log table

Revision ID: 7c4e1a9f2b6d
Revises: a47bc9e2d6f1
Create Date: 2026-12-02 10:00:00.000000

Append-only record of audit-worthy events. The resource references are soft
references (no FK, nullable) so rows survive deletion of the content they
reference and can describe events that don't act on a single resource.
Event-specific detail (eg. a parent transcription_id, the access basis,
the reason for privileged access) live in the ``metadata`` JSONB column.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "7c4e1a9f2b6d"
down_revision: str | None = "a47bc9e2d6f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _table_names() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    if "audit_log" in _table_names():
        return
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_datetime", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=True),
        sa.Column("resource_type", sa.Text(), nullable=True),
        sa.Column("resource_id", sa.Uuid(), nullable=True),
        sa.Column("resource_owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_audit_log_org_id"), "audit_log", ["org_id"], unique=False)
    op.create_index(op.f("ix_audit_log_resource_id"), "audit_log", ["resource_id"], unique=False)
    op.create_index(op.f("ix_audit_log_actor_user_id"), "audit_log", ["actor_user_id"], unique=False)
    op.create_index(op.f("ix_audit_log_resource_owner_user_id"), "audit_log", ["resource_owner_user_id"], unique=False)
    op.create_index(
        "ix_audit_log_metadata_transcription_id",
        "audit_log",
        [sa.text("(metadata->>'transcription_id')")],
        unique=False,
    )


def downgrade() -> None:
    if "audit_log" not in _table_names():
        return
    op.drop_index("ix_audit_log_metadata_transcription_id", table_name="audit_log")
    op.drop_index(op.f("ix_audit_log_resource_owner_user_id"), table_name="audit_log")
    op.drop_index(op.f("ix_audit_log_actor_user_id"), table_name="audit_log")
    op.drop_index(op.f("ix_audit_log_resource_id"), table_name="audit_log")
    op.drop_index(op.f("ix_audit_log_org_id"), table_name="audit_log")
    op.drop_table("audit_log")
