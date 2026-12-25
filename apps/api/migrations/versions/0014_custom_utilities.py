"""custom utilities

- `custom_utilities`: utilities the household adds, each shown from one spending category.
- A bill belongs to a built-in utility or to a custom one, never both.
- Bills and custom utilities can also be measured in litres or kilograms.

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

UNITS = "unit IN ('kwh', 'm3', 'l', 'kg')"


def upgrade() -> None:
    op.create_table(
        "custom_utilities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("unit", sa.String(length=20), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(UNITS, name=op.f("ck_custom_utilities_unit")),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_custom_utilities_category_id_categories"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_custom_utilities")),
        sa.UniqueConstraint("name", name=op.f("uq_custom_utilities_name")),
        sa.UniqueConstraint("category_id", name=op.f("uq_custom_utilities_category_id")),
    )
    op.drop_constraint(op.f("ck_utility_bills_unit"), "utility_bills", type_="check")
    op.create_check_constraint(op.f("ck_utility_bills_unit"), "utility_bills", UNITS)
    op.alter_column("utility_bills", "utility", existing_type=sa.String(length=20), nullable=True)
    op.add_column("utility_bills", sa.Column("custom_utility_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_utility_bills_custom_utility_id_custom_utilities"),
        "utility_bills",
        "custom_utilities",
        ["custom_utility_id"],
        ["id"],
    )
    op.create_index(
        op.f("ix_utility_bills_custom_utility_id"), "utility_bills", ["custom_utility_id"]
    )
    op.create_check_constraint(
        op.f("ck_utility_bills_one_utility"),
        "utility_bills",
        "(utility IS NULL) <> (custom_utility_id IS NULL)",
    )


def downgrade() -> None:
    op.execute("DELETE FROM utility_bills WHERE custom_utility_id IS NOT NULL")
    op.drop_constraint(op.f("ck_utility_bills_one_utility"), "utility_bills", type_="check")
    op.drop_index(op.f("ix_utility_bills_custom_utility_id"), "utility_bills")
    op.drop_constraint(
        op.f("fk_utility_bills_custom_utility_id_custom_utilities"),
        "utility_bills",
        type_="foreignkey",
    )
    op.drop_column("utility_bills", "custom_utility_id")
    op.alter_column("utility_bills", "utility", existing_type=sa.String(length=20), nullable=False)
    op.drop_constraint(op.f("ck_utility_bills_unit"), "utility_bills", type_="check")
    op.create_check_constraint(
        op.f("ck_utility_bills_unit"), "utility_bills", "unit IN ('kwh', 'm3')"
    )
    op.drop_table("custom_utilities")
