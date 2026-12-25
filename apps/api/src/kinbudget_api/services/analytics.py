"""Month-by-month views of the ledger. Spending is kind=expense only, as everywhere else."""

import datetime as dt
from collections import defaultdict
from statistics import median
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from kinbudget_api.models import Category, Kind, Transaction
from kinbudget_api.services import ledger

TREND_MONTHS = 12
# Looking at a month after the newest data, the chart reaches further back so that data stays in
# view, up to this many months in all.
TREND_MONTHS_MAX = 24
RECURRING_MONTHS = 6
# A repeating payment is seen in this many months, about once a month, for a similar amount.
RECURRING_MIN_MONTHS = 3
RECURRING_SPREAD = 0.35
# Subscription creep: a repeating payment that started in this many recent months is new, and one
# whose latest amount is this much above its usual amount went up.
NEW_MONTHS = 3
PRICE_RISE = 0.05
PRICE_RISE_MIN_CENTS = 100
# A surprise is a one-off expense this month of at least this much, and either this many times the
# usual expense in its category over the months before, or the first in that category.
SURPRISE_MIN_CENTS = 5_000
SURPRISE_FACTOR = 2.5
SURPRISE_MONTHS = 6
SURPRISE_LIMIT = 5


def month_of(day: dt.date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def shift(month: str, by: int) -> str:
    year, number = map(int, month.split("-"))
    year, index = divmod(year * 12 + number - 1 + by, 12)
    return f"{year:04d}-{index + 1:02d}"


def default_month(session: Session) -> str:
    """The newest month with a statement, as later months are still incomplete."""
    latest = ledger.latest_committed(session)
    if latest and latest.period_end:
        return month_of(latest.period_end)
    newest = session.scalar(select(func.max(Transaction.date)))
    return month_of(newest or dt.date.today())


def _between(session: Session, first: str, last: str) -> list[Transaction]:
    start = dt.date.fromisoformat(f"{first}-01")
    end = dt.date.fromisoformat(f"{shift(last, 1)}-01")
    return list(
        session.scalars(
            select(Transaction)
            .where(Transaction.date >= start, Transaction.date < end)
            .options(joinedload(Transaction.merchant))
            .order_by(Transaction.date, Transaction.id)
        )
    )


def _trend_start(session: Session, month: str) -> str:
    """The first month of the chart: a year back from the newest month with data up to `month`.

    Without this, moving past the newest data would push real months off the chart and fill it
    with empty ones.
    """
    end = dt.date.fromisoformat(f"{shift(month, 1)}-01")
    newest = session.scalar(select(func.max(Transaction.date)).where(Transaction.date < end))
    anchor = min(month, month_of(newest)) if newest else month
    return max(shift(anchor, 1 - TREND_MONTHS), shift(month, 1 - TREND_MONTHS_MAX))


def report(session: Session, month: str | None) -> dict[str, object]:
    month = month or default_month(session)
    rows = _between(session, _trend_start(session, month), month)
    # Start at the first month with anything in it, rather than showing a year of zeros.
    first = month_of(rows[0].date) if rows else month
    months = [first]
    while months[-1] < month:
        months.append(shift(months[-1], 1))

    categories = {c.id: c for c in session.scalars(select(Category))}
    spent: dict[str, int] = defaultdict(int)
    income: dict[str, int] = defaultdict(int)
    by_category: dict[int | None, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for row in rows:
        key = month_of(row.date)
        if row.kind is Kind.INCOME:
            income[key] += row.amount_cents
        elif row.kind is Kind.EXPENSE:
            spent[key] -= row.amount_cents
            category = categories.get(row.category_id) if row.category_id else None
            top = (category.parent_id or category.id) if category else None
            by_category[top][key] -= row.amount_cents

    previous = shift(month, -1)
    has_previous = previous >= first and bool(rows)
    breakdown = [
        {
            "id": key,
            "name": categories[key].name if key else None,
            "cents": values.get(month, 0),
            "previous_cents": values.get(previous, 0) if has_previous else None,
            "trend_cents": [values.get(m, 0) for m in months],
        }
        for key, values in by_category.items()
    ]
    breakdown.sort(key=lambda item: -sum(item["trend_cents"]))  # type: ignore[arg-type]
    breakdown.sort(key=lambda item: -item["cents"])  # type: ignore[operator]
    repeating = recurring(rows, month, first)
    newest = session.scalar(select(func.max(Transaction.date)))
    return {
        "month": month,
        # The last month worth looking at: the pages stop their month picker there.
        "latest_month": month_of(newest) if newest else None,
        "previous": previous if has_previous else None,
        "months": [
            {"month": m, "spending_cents": spent[m], "income_cents": income[m]} for m in months
        ],
        "categories": breakdown,
        "recurring": repeating,
        "surprises": surprises(rows, month, first, {r["key"] for r in repeating}),
    }


def _name(row: Transaction) -> str:
    return row.merchant.name if row.merchant else ledger.suggest_pattern(row.description)


def recurring(rows: list[Transaction], month: str, first: str) -> list[dict[str, Any]]:
    """Payments that come about once a month, plus anything the user marked as recurring.

    Each says whether it is new or went up, so subscription creep shows. `first` is the ledger's
    first month: a payment seen since then is not called new, as nothing earlier is known.
    """
    since = shift(month, 1 - RECURRING_MONTHS)
    groups: dict[str, list[Transaction]] = defaultdict(list)
    for row in rows:
        if row.kind is not Kind.EXPENSE or row.amount_cents >= 0 or month_of(row.date) < since:
            continue
        groups[ledger.normalise(_name(row))].append(row)

    found: list[dict[str, Any]] = []
    for key, items in groups.items():
        latest = items[-1]
        seen = {month_of(item.date) for item in items}
        amounts = [-item.amount_cents for item in items]
        typical = round(median(amounts))
        marked = any(item.recurring for item in items)
        regular = (
            len(seen) >= RECURRING_MIN_MONTHS
            and len(items) <= len(seen) + 1
            and max(amounts) - min(amounts) <= typical * RECURRING_SPREAD
        )
        # One not seen in this month or the one before has probably stopped.
        if not (regular or marked) or month_of(latest.date) < shift(month, -1):
            continue
        first_seen = min(seen)
        before = round(median(amounts[:-1])) if len(amounts) > 1 else None
        change = None
        if first_seen > max(first, since) and first_seen >= shift(month, 1 - NEW_MONTHS):
            change = "new"
        elif before is not None and amounts[-1] - before >= max(
            PRICE_RISE_MIN_CENTS, before * PRICE_RISE
        ):
            change = "up"
        found.append(
            {
                "key": key,
                "name": _name(latest),
                "category_id": latest.category_id,
                "typical_cents": typical,
                "latest_cents": amounts[-1],
                "previous_cents": before,
                "months_seen": len(seen),
                "first_month": first_seen,
                "last_date": latest.date,
                "marked": marked,
                "change": change,
            }
        )
    return sorted(found, key=lambda item: -item["typical_cents"])


def surprises(
    rows: list[Transaction], month: str, first: str, repeating: set[str]
) -> list[dict[str, Any]]:
    """Large one-off expenses this month, against what the same category usually costs.

    Repeating payments are left out: they are expected. Nothing is a surprise in the ledger's
    first month, as there is nothing to compare with.
    """
    if first >= month:
        return []
    since = shift(month, -SURPRISE_MONTHS)
    usual: dict[int | None, list[int]] = defaultdict(list)
    candidates: list[Transaction] = []
    for row in rows:
        if row.kind is not Kind.EXPENSE or row.amount_cents >= 0:
            continue
        when = month_of(row.date)
        if when == month:
            candidates.append(row)
        elif since <= when < month:
            usual[row.category_id].append(-row.amount_cents)

    found: list[dict[str, Any]] = []
    for row in candidates:
        cents = -row.amount_cents
        if cents < SURPRISE_MIN_CENTS or row.recurring:
            continue
        if ledger.normalise(_name(row)) in repeating:
            continue
        before = usual.get(row.category_id)
        typical = round(median(before)) if before else None
        if typical is None or cents >= typical * SURPRISE_FACTOR:
            found.append(
                {
                    "id": row.id,
                    "date": row.date,
                    "name": _name(row),
                    "category_id": row.category_id,
                    "cents": cents,
                    "typical_cents": typical,
                }
            )
    found.sort(key=lambda item: -item["cents"])
    return found[:SURPRISE_LIMIT]
