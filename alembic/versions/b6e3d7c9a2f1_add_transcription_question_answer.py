"""Store independent, cited answers against a transcription."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "b6e3d7c9a2f1"
down_revision = "7c4e1a9f2b6d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "transcription_question_answer",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_datetime", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_datetime", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("transcription_id", sa.Uuid(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(name="jobstatus", create_type=False),
            server_default="AWAITING_START",
            nullable=False,
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["transcription_id"], ["transcription.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_transcription_question_answer_transcription_id", "transcription_question_answer", ["transcription_id"]
    )


def downgrade() -> None:
    op.drop_table("transcription_question_answer")
