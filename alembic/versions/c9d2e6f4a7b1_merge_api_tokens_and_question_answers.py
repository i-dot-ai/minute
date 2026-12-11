"""Merge API tokens with the Q&A migration already deployed in dev.

Revision ID: c9d2e6f4a7b1
Revises: b1f4a7c9d2e6, b6e3d7c9a2f1
"""

from collections.abc import Sequence

revision: str = "c9d2e6f4a7b1"
down_revision: tuple[str, str] = ("b1f4a7c9d2e6", "b6e3d7c9a2f1")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
