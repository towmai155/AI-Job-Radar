"""Add composite indexes for conversation reads.

Revision ID: 20260721_0018
Revises: 20260721_0017
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20260721_0018"
down_revision = "20260721_0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_knowledge_conversations_user_updated",
        "knowledge_conversations",
        ["user_id", sa.text("updated_at DESC")],
    )
    op.create_index(
        "ix_knowledge_messages_conversation_created",
        "knowledge_messages",
        ["conversation_id", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_knowledge_messages_conversation_created", table_name="knowledge_messages"
    )
    op.drop_index(
        "ix_knowledge_conversations_user_updated", table_name="knowledge_conversations"
    )
