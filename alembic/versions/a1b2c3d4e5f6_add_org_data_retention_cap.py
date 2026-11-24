"""add org data retention cap

Revision ID: a1b2c3d4e5f6
Revises: 8b229444d54b
Create Date: 2026-11-27 14:00:00.000000

Adds ``organisation.data_retention_days`` (nullable). NULL = no org-level cap.
Effective retention for org-owned content is the stricter of the user's own
setting and this cap (NULL treated as "no limit"); personal content is
unaffected.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "8b229444d54b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns(table: str) -> set[str]:
    return {col["name"] for col in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "data_retention_days" not in _columns("organisation"):
        op.add_column("organisation", sa.Column("data_retention_days", sa.Integer(), nullable=True))


def downgrade() -> None:
    if "data_retention_days" in _columns("organisation"):
        op.drop_column("organisation", "data_retention_days")
