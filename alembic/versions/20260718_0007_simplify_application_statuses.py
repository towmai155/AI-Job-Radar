"""Normalize applications to the lightweight local statuses.

Revision ID: 20260718_0007
Revises: 20260718_0006
Create Date: 2026-07-18 07:30:00
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20260718_0007"
down_revision = "20260718_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text("UPDATE applications SET status = 'DRAFT' WHERE status = 'READY_FOR_REVIEW'")
    )
    op.execute(sa.text("UPDATE applications SET status = 'APPROVED' WHERE status = 'SUBMITTING'"))
    op.execute(sa.text("UPDATE applications SET status = 'FAILED' WHERE status = 'WITHDRAWN'"))


def downgrade() -> None:
    op.execute(
        sa.text("UPDATE applications SET status = 'READY_FOR_REVIEW' WHERE status = 'DRAFT'")
    )
