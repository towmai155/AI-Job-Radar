"""Make interview answer scoring request-idempotent.

Revision ID: 20260917_0023
Revises: 20260917_0022
"""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "20260917_0023"
down_revision = "20260917_0022"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.add_column("interview_turns", sa.Column("answer_request_id", UUID, nullable=True))
    op.create_unique_constraint("uq_interview_turns_answer_request", "interview_turns", ["answer_request_id"])

def downgrade() -> None:
    op.drop_constraint("uq_interview_turns_answer_request", "interview_turns", type_="unique")
    op.drop_column("interview_turns", "answer_request_id")
