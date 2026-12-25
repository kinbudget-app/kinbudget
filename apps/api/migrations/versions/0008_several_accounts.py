"""several bank accounts

An account type is no longer unique: there can be many bank accounts, and still one cash account.
Each statement belongs to an account (the existing ones to the existing bank account).

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(op.f("uq_accounts_type"), "accounts", type_="unique")
    op.create_index(
        "uq_accounts_one_cash",
        "accounts",
        ["type"],
        unique=True,
        postgresql_where=sa.text("type = 'cash'"),
    )

    op.add_column("statement_imports", sa.Column("account_id", sa.Integer(), nullable=True))
    op.execute(
        "UPDATE statement_imports SET account_id = "
        "(SELECT id FROM accounts WHERE type = 'bank' ORDER BY id LIMIT 1)"
    )
    op.alter_column("statement_imports", "account_id", nullable=False)
    op.create_foreign_key(
        op.f("fk_statement_imports_account_id_accounts"),
        "statement_imports",
        "accounts",
        ["account_id"],
        ["id"],
    )
    op.create_index(op.f("ix_statement_imports_account_id"), "statement_imports", ["account_id"])
    op.drop_constraint(op.f("uq_statement_imports_number"), "statement_imports", type_="unique")
    op.create_unique_constraint(
        op.f("uq_statement_imports_account_id"),
        "statement_imports",
        ["account_id", "number", "period_start"],
    )


def downgrade() -> None:
    op.drop_constraint(op.f("uq_statement_imports_account_id"), "statement_imports", type_="unique")
    op.create_unique_constraint(
        op.f("uq_statement_imports_number"), "statement_imports", ["number", "period_start"]
    )
    op.drop_index(op.f("ix_statement_imports_account_id"), table_name="statement_imports")
    op.drop_constraint(
        op.f("fk_statement_imports_account_id_accounts"), "statement_imports", type_="foreignkey"
    )
    op.drop_column("statement_imports", "account_id")
    op.drop_index("uq_accounts_one_cash", table_name="accounts")
    op.create_unique_constraint(op.f("uq_accounts_type"), "accounts", ["type"])
