"""subscriptions plugins

- `kind` also allows "subscriptions": a service that keeps the household's subscriptions.
- `adapter` says which app such a plugin is: "wallos", or "json" for Kinbudget's own format.

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_plugins_kind"), "plugins", type_="check")
    op.create_check_constraint(
        op.f("ck_plugins_kind"), "plugins", "kind IN ('mail', 'subscriptions', 'other')"
    )
    op.add_column("plugins", sa.Column("adapter", sa.String(length=20), nullable=True))
    op.create_check_constraint(
        op.f("ck_plugins_adapter"), "plugins", "adapter IN ('wallos', 'json')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM plugins WHERE kind = 'subscriptions'")
    op.drop_constraint(op.f("ck_plugins_adapter"), "plugins", type_="check")
    op.drop_column("plugins", "adapter")
    op.drop_constraint(op.f("ck_plugins_kind"), "plugins", type_="check")
    op.create_check_constraint(op.f("ck_plugins_kind"), "plugins", "kind IN ('mail', 'other')")
