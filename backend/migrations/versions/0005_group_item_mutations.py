"""Persist authenticated shared cart operation receipts."""

import sqlalchemy as sa
from alembic import op

revision = "0005_group_item_mutations"
down_revision = "0004_group_stream_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "group_item_mutations",
        sa.Column(
            "participant_id",
            sa.Uuid(),
            sa.ForeignKey("group_participants.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("operation_id", sa.Uuid(), primary_key=True),
        sa.Column("fingerprint", sa.Text(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("group_item_mutations")
