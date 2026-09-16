"""Persist resumable interview-preparation Agent runs.

Revision ID: 20260916_0019
Revises: 20260721_0018
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20260916_0019"
down_revision = "20260721_0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "interview_prep_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["knowledge_conversations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_interview_prep_runs_user_id", "interview_prep_runs", ["user_id"])
    op.create_index(
        "ix_interview_prep_runs_conversation_id", "interview_prep_runs", ["conversation_id"]
    )
    op.create_index("ix_interview_prep_runs_status", "interview_prep_runs", ["status"])
    op.create_index(
        "ix_interview_prep_runs_user_updated",
        "interview_prep_runs",
        ["user_id", sa.text("updated_at DESC")],
    )
    op.create_index(
        "ix_interview_prep_runs_conversation_status",
        "interview_prep_runs",
        ["conversation_id", "status"],
    )


def downgrade() -> None:
    op.drop_table("interview_prep_runs")
