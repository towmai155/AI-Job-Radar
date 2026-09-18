"""Track whether a generated professional artifact reached its business record.

Revision ID: 20260917_0022
Revises: 20260916_0021
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "20260917_0022"
down_revision = "20260916_0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("professional_artifacts", sa.Column("business_record_id", UUID, nullable=True))


def downgrade() -> None:
    op.drop_column("professional_artifacts", "business_record_id")
