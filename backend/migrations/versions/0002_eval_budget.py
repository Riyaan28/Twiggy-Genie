"""Allow the evaluation contract's wider budget range.

Revision ID: 0002_eval_budget
Revises: 0001_init
"""
from alembic import op

revision = "0002_eval_budget"
down_revision = "0001_init"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("user_profiles_default_budget_check", "user_profiles", type_="check")
    op.create_check_constraint(
        "profile_budget_ck", "user_profiles", "default_budget BETWEEN 1 AND 100000"
    )


def downgrade() -> None:
    # PostgreSQL rejects the downgrade if wider values still exist.
    op.drop_constraint("profile_budget_ck", "user_profiles", type_="check")
    op.create_check_constraint(
        "user_profiles_default_budget_check",
        "user_profiles",
        "default_budget BETWEEN 50 AND 20000",
    )
