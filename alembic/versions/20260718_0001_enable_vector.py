"""Enable pgvector for AI Job Radar.

Revision ID: 20260718_0001
Revises:
Create Date: 2026-07-18 00:00:00
"""

from __future__ import annotations

from alembic import op

revision = "20260718_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade() -> None:
    op.execute("DROP EXTENSION IF EXISTS vector")
