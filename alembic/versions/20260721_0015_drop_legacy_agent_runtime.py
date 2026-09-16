"""Drop the retired Agent task runtime tables.

Revision ID: 20260721_0015
Revises: 20260721_0014
"""

from alembic import op

revision = "20260721_0015"
down_revision = "20260721_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("execution_events")
    op.drop_table("agent_steps")
    op.drop_table("agent_tasks")


def downgrade() -> None:
    raise RuntimeError("Legacy Agent runtime tables cannot be restored after retirement.")
