"""where Kinbudget is in gmail-service's stored feed

`mailbox_state` gets the feed's epoch and the last revision read, and which way mail was last read
("feed" or "jobs"). The old UID columns stay: they are used when the service has no feed.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("mailbox_state", sa.Column("feed_epoch", sa.String(length=50), nullable=True))
    op.add_column(
        "mailbox_state",
        sa.Column("feed_rev", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.alter_column("mailbox_state", "feed_rev", server_default=None)
    op.add_column("mailbox_state", sa.Column("source", sa.String(length=10), nullable=True))


def downgrade() -> None:
    op.drop_column("mailbox_state", "source")
    op.drop_column("mailbox_state", "feed_rev")
    op.drop_column("mailbox_state", "feed_epoch")
