"""plugins can be reached at an address, and can be other services

- `connection`: "cluster" (namespace, service, port) or "address" (scheme, host, port), for a service
  on another computer or in Docker on the home network.
- `kind` also allows "other": a service that is listed and tested, with no role in the app yet.
- namespace and service are only needed for a cluster connection.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "plugins",
        sa.Column(
            "connection",
            sa.String(length=20),
            nullable=False,
            server_default="cluster",
        ),
    )
    op.alter_column("plugins", "connection", server_default=None)
    op.create_check_constraint(
        op.f("ck_plugins_connection"), "plugins", "connection IN ('cluster', 'address')"
    )
    op.add_column("plugins", sa.Column("host", sa.String(length=255), nullable=True))
    op.add_column(
        "plugins",
        sa.Column("scheme", sa.String(length=5), nullable=False, server_default="http"),
    )
    op.alter_column("plugins", "scheme", server_default=None)
    op.alter_column("plugins", "namespace", existing_type=sa.String(length=63), nullable=True)
    op.alter_column("plugins", "service", existing_type=sa.String(length=63), nullable=True)
    op.drop_constraint(op.f("ck_plugins_kind"), "plugins", type_="check")
    op.create_check_constraint(op.f("ck_plugins_kind"), "plugins", "kind IN ('mail', 'other')")


def downgrade() -> None:
    op.execute("DELETE FROM plugins WHERE connection = 'address' OR kind = 'other'")
    op.drop_constraint(op.f("ck_plugins_kind"), "plugins", type_="check")
    op.create_check_constraint(op.f("ck_plugins_kind"), "plugins", "kind IN ('mail')")
    op.alter_column("plugins", "service", existing_type=sa.String(length=63), nullable=False)
    op.alter_column("plugins", "namespace", existing_type=sa.String(length=63), nullable=False)
    op.drop_column("plugins", "scheme")
    op.drop_column("plugins", "host")
    op.drop_constraint(op.f("ck_plugins_connection"), "plugins", type_="check")
    op.drop_column("plugins", "connection")
