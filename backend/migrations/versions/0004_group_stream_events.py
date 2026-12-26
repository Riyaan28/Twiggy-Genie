"""Persist public group stream snapshots for reconnection."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0004_group_stream_events"
down_revision = "0003_cancel_reason"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "group_stream_events",
        sa.Column("group_id", UUID(), sa.ForeignKey("group_orders.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("seq", sa.BigInteger(), primary_key=True),
        sa.Column("payload", JSONB(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("group_stream_events")
