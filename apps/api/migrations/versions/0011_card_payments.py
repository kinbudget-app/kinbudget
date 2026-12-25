"""mark the two sides of a payment to a credit card

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "transactions",
        sa.Column("card_payment", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.alter_column("transactions", "card_payment", server_default=None)


def downgrade() -> None:
    op.drop_column("transactions", "card_payment")
