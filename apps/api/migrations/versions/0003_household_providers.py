"""water heating category and household provider rules

Adds to an existing household what a new one gets from the starting data. A new, empty database is
left alone.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

# text to look for, category, name shown
PROVIDERS = [
    ("ENDESA", "Electricity", "Endesa"),
    ("EPAL", "Water", "EPAL"),
    ("PETROGAL", "Gas", "Petrogal"),
    ("VERDAI", "Water heating", "Verdai"),
    ("VODAFONE", "Internet and phone", "Vodafone"),
    ("DIGI", "Internet and phone", "Digi"),
    ("AMIGO", "Internet and phone", "Amigo"),
]


def upgrade() -> None:
    db = op.get_bind()

    def scalar(sql: str, **values: object) -> int | None:
        return db.execute(sa.text(sql), values).scalar()

    utilities = scalar("SELECT id FROM categories WHERE name = 'Utilities' AND parent_id IS NULL")
    if utilities is None:
        return
    child = "SELECT id FROM categories WHERE name = :name AND parent_id = :parent"
    if scalar(child, name="Water heating", parent=utilities) is None:
        db.execute(
            sa.text(
                "INSERT INTO categories (name, parent_id, essential) "
                "VALUES ('Water heating', :parent, true)"
            ),
            {"parent": utilities},
        )
    # The earlier starting rule only knew the longer name.
    db.execute(
        sa.text(
            "UPDATE rules SET pattern = 'DIGI' WHERE pattern = 'DIGI PORTUGAL' AND priority = 200"
        )
    )
    for pattern, category, name in PROVIDERS:
        category_id = scalar(child, name=category, parent=utilities)
        if category_id is None:  # renamed or removed by the household
            continue
        merchant = scalar("SELECT id FROM merchants WHERE lower(name) = lower(:name)", name=name)
        if merchant is None:
            merchant = scalar("INSERT INTO merchants (name) VALUES (:name) RETURNING id", name=name)
        values = {"pattern": pattern, "category": category_id, "merchant": merchant}
        rule = scalar("SELECT id FROM rules WHERE upper(pattern) = :pattern LIMIT 1", **values)
        if rule is None:
            db.execute(
                sa.text(
                    "INSERT INTO rules (priority, match_type, pattern, category_id, merchant_id) "
                    "VALUES (200, 'contains', :pattern, :category, :merchant)"
                ),
                values,
            )
        else:  # only a starting rule gets the name; the household's own rules are left as they are
            db.execute(
                sa.text(
                    "UPDATE rules SET merchant_id = :merchant "
                    "WHERE id = :rule AND priority = 200 AND merchant_id IS NULL"
                ),
                {"merchant": merchant, "rule": rule},
            )


def downgrade() -> None:
    pass  # categories and rules may be in use
