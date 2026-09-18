"""Add browser-captured job ranking snapshots."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20260918_0025"
down_revision = "20260917_0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "job_captures",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_site", sa.String(length=40), nullable=False),
        sa.Column("company", sa.String(length=240), nullable=False),
        sa.Column("job_title", sa.String(length=240), nullable=False),
        sa.Column("salary", sa.String(length=120), nullable=True),
        sa.Column("location", sa.String(length=120), nullable=True),
        sa.Column("job_url", sa.String(length=2048), nullable=True),
        sa.Column("captured_page_url", sa.String(length=2048), nullable=True),
        sa.Column("job_description", sa.Text(), nullable=False),
        sa.Column("raw_job_text", sa.Text(), nullable=False),
        sa.Column("job_tags", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("hr_name", sa.String(length=120), nullable=True),
        sa.Column("hr_status", sa.String(length=120), nullable=True),
        sa.Column("hr_active_score", sa.Integer(), nullable=True),
        sa.Column("match_score", sa.Integer(), nullable=False),
        sa.Column("score_breakdown", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("score_level", sa.String(length=24), nullable=False),
        sa.Column("recommendation", sa.Text(), nullable=False),
        sa.Column("composite_score", sa.Integer(), nullable=False),
        sa.Column("card_index", sa.Integer(), nullable=True),
        sa.Column("job_unique_key", sa.String(length=64), nullable=False),
        sa.Column("scan_session_id", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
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
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "job_unique_key", name="uq_job_captures_user_key"),
    )
    op.create_index("ix_job_captures_job_id", "job_captures", ["job_id"])
    op.create_index("ix_job_captures_job_title", "job_captures", ["job_title"])
    op.create_index("ix_job_captures_location", "job_captures", ["location"])
    op.create_index("ix_job_captures_composite_score", "job_captures", ["composite_score"])
    op.create_index("ix_job_captures_scan_session_id", "job_captures", ["scan_session_id"])
    op.create_index("ix_job_captures_status", "job_captures", ["status"])
    op.create_index("ix_job_captures_user_id", "job_captures", ["user_id"])
    op.create_index(
        "ix_job_captures_user_composite",
        "job_captures",
        ["user_id", sa.text("composite_score DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_job_captures_user_composite", table_name="job_captures")
    op.drop_index("ix_job_captures_user_id", table_name="job_captures")
    op.drop_index("ix_job_captures_status", table_name="job_captures")
    op.drop_index("ix_job_captures_scan_session_id", table_name="job_captures")
    op.drop_index("ix_job_captures_composite_score", table_name="job_captures")
    op.drop_index("ix_job_captures_location", table_name="job_captures")
    op.drop_index("ix_job_captures_job_title", table_name="job_captures")
    op.drop_index("ix_job_captures_job_id", table_name="job_captures")
    op.drop_table("job_captures")
