"""Persist the interview question selection mode."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20260917_0024"
down_revision = "20260917_0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "interview_sessions",
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="hybrid"),
    )


def downgrade() -> None:
    op.drop_column("interview_sessions", "mode")
