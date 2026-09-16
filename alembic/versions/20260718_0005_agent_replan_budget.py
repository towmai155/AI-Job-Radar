"""Persist the Agent replan budget.

Revision ID: 20260718_0005
Revises: 20260718_0004
Create Date: 2026-07-18 04:00:00
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20260718_0005"
down_revision = "20260718_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agent_tasks",
        sa.Column("consumed_replans", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("agent_tasks", "consumed_replans")
