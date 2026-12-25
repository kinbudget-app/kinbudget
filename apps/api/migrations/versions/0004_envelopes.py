"""envelope allocations, income categories, and discretionary wording

- `essential` becomes `non_discretionary` on categories and transactions. Same meaning, same values.
- Categories get `is_income`, set for the starting "Income" group and what is inside it.
- New `allocations` table: money planned for a category in a month.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("categories", "essential", new_column_name="non_discretionary")
    op.alter_column("transactions", "essential", new_column_name="non_discretionary")

    op.add_column(
        "categories",
        sa.Column("is_income", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.alter_column("categories", "is_income", server_default=None)
    op.execute(
        """
        UPDATE categories SET is_income = true
        WHERE (name = 'Income' AND parent_id IS NULL)
           OR parent_id IN (SELECT id FROM categories WHERE name = 'Income' AND parent_id IS NULL)
        """
    )

    op.create_table(
        "allocations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("month", sa.String(length=7), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("amount_cents > 0", name=op.f("ck_allocations_amount_positive")),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_allocations_category_id_categories"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_allocations")),
        sa.UniqueConstraint("category_id", "month", name=op.f("uq_allocations_category_id")),
    )


def downgrade() -> None:
    op.drop_table("allocations")
    op.drop_column("categories", "is_income")
    op.alter_column("transactions", "non_discretionary", new_column_name="essential")
    op.alter_column("categories", "non_discretionary", new_column_name="essential")
