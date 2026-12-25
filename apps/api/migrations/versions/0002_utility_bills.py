"""utility bills

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=20)


def upgrade() -> None:
    op.create_table(
        "utility_bills",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("utility", _enum("utility", "electricity", "water", "gas"), nullable=False),
        sa.Column("provider", sa.String(length=100), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("consumption_milli", sa.BigInteger(), nullable=False),
        sa.Column("unit", _enum("unit", "kwh", "m3"), nullable=False),
        sa.Column("total_cents", sa.BigInteger(), nullable=False),
        sa.Column("energy_cents", sa.BigInteger(), nullable=True),
        sa.Column("fixed_cents", sa.BigInteger(), nullable=True),
        sa.Column("tax_cents", sa.BigInteger(), nullable=True),
        sa.Column("estimated", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.String(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "period_end >= period_start", name=op.f("ck_utility_bills_period_in_order")
        ),
        sa.CheckConstraint(
            "consumption_milli >= 0", name=op.f("ck_utility_bills_consumption_not_negative")
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_utility_bills_document_id_documents"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_utility_bills")),
    )
    op.create_index(op.f("ix_utility_bills_utility"), "utility_bills", ["utility"])
    op.create_index(op.f("ix_utility_bills_document_id"), "utility_bills", ["document_id"])


def downgrade() -> None:
    op.drop_table("utility_bills")
