"""Store the reason supplied when a user cancels an order."""

import sqlalchemy as sa
from alembic import op

revision = "0003_cancel_reason"
down_revision = "0002_eval_budget"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("cancellation_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("orders", "cancellation_reason")
