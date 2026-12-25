"""credit card accounts

Revision ID: 0010
Revises: 0009
"""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_accounts_type"), "accounts", type_="check")
    op.create_check_constraint(
        op.f("ck_accounts_type"), "accounts", "type IN ('bank', 'cash', 'credit')"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM accounts WHERE type = 'credit' AND id NOT IN "
        "(SELECT account_id FROM transactions UNION SELECT account_id FROM statement_imports)"
    )
    op.drop_constraint(op.f("ck_accounts_type"), "accounts", type_="check")
    op.create_check_constraint(op.f("ck_accounts_type"), "accounts", "type IN ('bank', 'cash')")
