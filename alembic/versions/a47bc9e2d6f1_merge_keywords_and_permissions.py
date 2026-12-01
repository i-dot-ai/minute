"""Merge keyword search and organisation permissions migrations.

Revision ID: a47bc9e2d6f1
Revises: e057b2ae68a1, 8b229444d54b
"""

from collections.abc import Sequence

revision: str = "a47bc9e2d6f1"
down_revision: tuple[str, str] = ("e057b2ae68a1", "8b229444d54b")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
