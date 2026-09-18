"""M5 immutable generated professional artifacts.

Revision ID: 20260916_0021
Revises: 20260916_0020
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "20260916_0021"
down_revision = "20260916_0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("professional_artifacts",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", UUID, sa.ForeignKey("agent_tasks.id", ondelete="SET NULL")),
        sa.Column("kind", sa.String(64), nullable=False),
        sa.Column("schema_version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("target", JSONB, nullable=False),
        sa.Column("content", JSONB, nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    for column in ("user_id", "task_id", "kind", "content_hash"):
        op.create_index(f"ix_professional_artifacts_{column}", "professional_artifacts", [column])


def downgrade() -> None:
    op.drop_table("professional_artifacts")
