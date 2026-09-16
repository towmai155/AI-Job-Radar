"""Add persisted conversation summaries for bounded context.

Revision ID: 20260721_0017
Revises: 20260721_0016
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20260721_0017"
down_revision = "20260721_0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "knowledge_conversations",
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
    )
    op.add_column(
        "knowledge_conversations",
        sa.Column("summarized_message_count", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("knowledge_conversations", "summarized_message_count")
    op.drop_column("knowledge_conversations", "summary")
