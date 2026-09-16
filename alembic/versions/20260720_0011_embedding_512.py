"""Change RAG embeddings from 384 to 512 dimensions.

Revision ID: 20260720_0011
Revises: 20260718_0010
Create Date: 2026-07-20 12:00:00
"""

from __future__ import annotations

from pgvector.sqlalchemy import VECTOR

from alembic import op

revision = "20260720_0011"
down_revision = "20260718_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "knowledge_chunks",
        "embedding",
        type_=VECTOR(512),
        postgresql_using=(
            "((embedding::real[]) || array_fill(0::real, ARRAY[128]))::vector(512)"
        ),
    )


def downgrade() -> None:
    op.alter_column(
        "knowledge_chunks",
        "embedding",
        type_=VECTOR(384),
        postgresql_using="(embedding::real[])[1:384]::vector(384)",
    )
