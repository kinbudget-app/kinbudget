"""Envelope budgeting, worked out from the ledger every time it is asked for.

Nothing here is stored except what the user planned (`Allocation`). Activity and balances come
from transactions, so they cannot drift from them.

For each envelope (a category) and month:

    available = carried in + planned + activity

- Activity is the sum of `kind = expense` transactions in the category, so spending is negative and
  a refund is positive. Income and transfers never count.
- Money left in an envelope carries into the next month. Overspending does not: the envelope starts
  the next month at zero, and the overspent amount is taken from "to assign" instead.

    to assign = income received - money planned - earlier overspending

All three sums start at the first month with a plan, or at the month asked for if that is earlier.

To help build a plan, the report also gives a typical month's income (for pay that varies), and
`fill_from_history` plans empty envelopes from what they cost in recent months.
"""

import datetime as dt
from collections import defaultdict
from statistics import median
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from kinbudget_api.models import Allocation, Category, Kind, Transaction
from kinbudget_api.services.analytics import shift

# A guard against a plan typed into the wrong year, which would otherwise walk through decades.
MAX_MONTHS = 60
# Months looked back on for a typical income, and for planning from recent spending.
INCOME_MONTHS = 6
HISTORY_MONTHS = 3


def _first_day(month: str) -> dt.date:
    return dt.date.fromisoformat(f"{month}-01")


def _flows(
    session: Session, first: str, last: str
) -> tuple[dict[str, int], dict[tuple[str, int | None], int]]:
    """Income per month, and expense activity per month and category."""
    month = func.to_char(Transaction.date, "YYYY-MM")
    rows = session.execute(
        select(month, Transaction.kind, Transaction.category_id, func.sum(Transaction.amount_cents))
        .where(
            Transaction.date >= _first_day(first),
            Transaction.date < _first_day(shift(last, 1)),
            Transaction.kind.in_([Kind.EXPENSE, Kind.INCOME]),
        )
        .group_by(month, Transaction.kind, Transaction.category_id)
    )
    income: dict[str, int] = defaultdict(int)
    activity: dict[tuple[str, int | None], int] = defaultdict(int)
    for when, kind, category_id, cents in rows:
        if kind is Kind.INCOME:
            income[when] += int(cents)
        else:
            activity[(when, category_id)] += int(cents)
    return income, activity


def _start(session: Session, month: str) -> str:
    planned_from = session.scalar(select(func.min(Allocation.month)))
    start = min(planned_from or month, month)
    return max(start, shift(month, 1 - MAX_MONTHS))


def report(session: Session, month: str) -> dict[str, Any]:
    categories = list(session.scalars(select(Category).order_by(Category.id)))
    envelopes = {c.id: c for c in categories if not c.is_income}
    start = _start(session, month)
    income, activity = _flows(session, start, month)
    planned: dict[tuple[str, int], int] = {
        (a.month, a.category_id): a.amount_cents
        for a in session.scalars(
            select(Allocation).where(Allocation.month >= start, Allocation.month <= month)
        )
    }

    carry: dict[int, int] = {}
    carried: dict[int, int] = {}
    balance: dict[int, int] = {}
    income_total = planned_total = overspent_before = 0
    overspent = to_assign = 0
    current = start
    while True:
        income_total += income[current]
        planned_total += sum(v for (m, _), v in planned.items() if m == current)
        carried = carry
        balance = {
            c: carried.get(c, 0) + planned.get((current, c), 0) + activity.get((current, c), 0)
            for c in envelopes
        }
        overspent = -sum(b for b in balance.values() if b < 0)
        to_assign = income_total - planned_total - overspent_before
        if current == month:
            break
        overspent_before += overspent
        carry = {c: b for c, b in balance.items() if b > 0}
        current = shift(current, 1)

    def row(category: Category) -> dict[str, Any]:
        return {
            "category_id": category.id,
            "name": category.name,
            "non_discretionary": category.non_discretionary,
            "carried_cents": carried.get(category.id, 0),
            "planned_cents": planned.get((month, category.id), 0),
            "activity_cents": activity.get((month, category.id), 0),
            "available_cents": balance[category.id],
        }

    def untouched(item: dict[str, Any]) -> bool:
        return not any(item[k] for k in ("carried_cents", "planned_cents", "activity_cents"))

    children: dict[int, list[Category]] = defaultdict(list)
    for category in envelopes.values():
        if category.parent_id is not None:
            children[category.parent_id].append(category)

    groups: list[dict[str, Any]] = []
    for top in (c for c in envelopes.values() if c.parent_id is None):
        rows = [row(child) for child in children[top.id]]
        own = row(top)
        # A category with nothing inside it is an envelope itself. One with sub-categories shows
        # its own figures only if something was recorded straight against it.
        if not rows or not untouched(own):
            rows.insert(0, own)
        groups.append(
            {
                "id": top.id,
                "name": top.name,
                "non_discretionary": top.non_discretionary,
                "rows": rows,
                **{
                    key: sum(r[key] for r in rows)
                    for key in (
                        "carried_cents",
                        "planned_cents",
                        "activity_cents",
                        "available_cents",
                    )
                },
            }
        )

    all_rows = [r for g in groups for r in g["rows"]]

    def nature(flag: bool) -> dict[str, int]:
        chosen = [r for r in all_rows if r["non_discretionary"] is flag]
        return {
            "planned_cents": sum(r["planned_cents"] for r in chosen),
            "activity_cents": sum(r["activity_cents"] for r in chosen),
        }

    in_envelopes = set(envelopes)
    return {
        "month": month,
        "started": start,
        "income_cents": income[month],
        "typical_income_cents": typical_income(session, month),
        "planned_cents": sum(r["planned_cents"] for r in all_rows),
        "activity_cents": sum(r["activity_cents"] for r in all_rows),
        "overspent_cents": overspent,
        "to_assign_cents": to_assign,
        "uncategorised_cents": sum(
            cents
            for (when, category_id), cents in activity.items()
            if when == month and category_id not in in_envelopes
        ),
        "non_discretionary": nature(True),
        "discretionary": nature(False),
        "groups": groups,
    }


def typical_income(session: Session, month: str) -> int:
    """The median income of the months before this one that had any, so one odd month does not
    move it. Zero when there is no earlier income."""
    income, _ = _flows(session, shift(month, -INCOME_MONTHS), shift(month, -1))
    earned = [cents for cents in income.values() if cents > 0]
    return round(median(earned)) if earned else 0


def fill_from_history(session: Session, month: str) -> int:
    """Plan each empty envelope at its average monthly spending over the last few months.

    The average counts only months with something in the ledger, so a household that started
    last month is not divided by three. Amounts are rounded up to whole units. Envelopes that
    already have a plan this month are left alone. Returns how many were filled.
    """
    income, activity = _flows(session, shift(month, -HISTORY_MONTHS), shift(month, -1))
    months = {when for when in income} | {when for when, _ in activity}
    if not months:
        return 0
    spent: dict[int, int] = defaultdict(int)
    for (_, category_id), cents in activity.items():
        if category_id is not None:
            spent[category_id] -= cents
    envelopes = set(session.scalars(select(Category.id).where(Category.is_income.is_(False))))
    have = set(session.scalars(select(Allocation.category_id).where(Allocation.month == month)))
    filled = 0
    for category_id, cents in spent.items():
        average = -(-cents // len(months))  # rounded up, in cents
        whole = -(-average // 100) * 100
        if category_id in envelopes and category_id not in have and whole > 0:
            session.add(Allocation(category_id=category_id, month=month, amount_cents=whole))
            filled += 1
    session.flush()
    return filled


def set_allocation(session: Session, category_id: int, month: str, amount_cents: int) -> None:
    """Plan an amount for one envelope and month. Zero removes the plan."""
    existing = session.scalar(
        select(Allocation).where(Allocation.category_id == category_id, Allocation.month == month)
    )
    if amount_cents == 0:
        if existing:
            session.delete(existing)
    elif existing:
        existing.amount_cents = amount_cents
    else:
        session.add(Allocation(category_id=category_id, month=month, amount_cents=amount_cents))
    session.flush()


def copy_previous(session: Session, month: str) -> int:
    """Copy last month's plan into envelopes that have no plan yet this month."""
    before = list(session.scalars(select(Allocation).where(Allocation.month == shift(month, -1))))
    have = set(session.scalars(select(Allocation.category_id).where(Allocation.month == month)))
    fresh = [a for a in before if a.category_id not in have]
    session.add_all(
        Allocation(category_id=a.category_id, month=month, amount_cents=a.amount_cents)
        for a in fresh
    )
    session.flush()
    return len(fresh)
