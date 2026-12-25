"""household currency

- `app_settings.currency`: the household's currency, an ISO code. Empty means EUR.
- `app_settings.number_locale`: how numbers are written, such as de-DE for 1.234,56.
  Empty means en-IE (1,234.56).

Revision ID: 0015
Revises: 0014
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("app_settings", sa.Column("currency", sa.String(length=3), nullable=True))
    op.add_column("app_settings", sa.Column("number_locale", sa.String(length=10), nullable=True))


def downgrade() -> None:
    op.drop_column("app_settings", "number_locale")
    op.drop_column("app_settings", "currency")
