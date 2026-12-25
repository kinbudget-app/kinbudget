"""Utility bills: keep them, and compare each one with the one before."""

import hashlib
from fractions import Fraction
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from kinbudget_api.models import (
    Category,
    CustomUtility,
    Document,
    DocumentSource,
    StatementImport,
    UtilityBill,
)
from kinbudget_api.services import statements


class BillConflict(Exception):
    """The bill or its file clashes with what is already here."""


def nearest(value: Fraction) -> int:
    """Rounded to a whole number, with halves going away from zero."""
    size = int(abs(value) + Fraction(1, 2))
    return size if value >= 0 else -size


def change(now: Fraction | int, before: Fraction | int) -> int | None:
    """In tenths of a percent. There is no percentage against nothing or against a credit."""
    return nearest(Fraction(now - before) / before * 1000) if before > 0 else None


def days(bill: UtilityBill) -> int:
    return (bill.period_end - bill.period_start).days + 1


def unit_price(bill: UtilityBill) -> Fraction | None:
    """Cents per unit."""
    if bill.consumption_milli == 0:
        return None
    return Fraction(bill.total_cents * 1000, bill.consumption_milli)


def compare(now: UtilityBill, before: UtilityBill) -> dict[str, Any]:
    same_unit = now.unit is before.unit
    price, old_price = unit_price(now), unit_price(before)
    consumption_effect = price_effect = None
    if same_unit and price is not None and old_price is not None:
        consumption_effect = nearest(
            (now.consumption_milli - before.consumption_milli) * old_price / 1000
        )
        # The rest, so that the two always add up exactly. It includes changes in fixed charges.
        price_effect = now.total_cents - before.total_cents - consumption_effect
    return {
        "previous_start": before.period_start,
        "previous_end": before.period_end,
        "previous_estimated": before.estimated,
        "cost": change(now.total_cents, before.total_cents),
        "consumption": change(now.consumption_milli, before.consumption_milli)
        if same_unit
        else None,
        "unit_price": change(price, old_price)
        if same_unit and price is not None and old_price is not None
        else None,
        "cost_per_day": change(
            Fraction(now.total_cents, days(now)), Fraction(before.total_cents, days(before))
        ),
        "consumption_per_day": change(
            Fraction(now.consumption_milli, days(now)),
            Fraction(before.consumption_milli, days(before)),
        )
        if same_unit
        else None,
        "consumption_effect_cents": consumption_effect,
        "price_effect_cents": price_effect,
    }


def report(session: Session) -> list[dict[str, Any]]:
    """Every bill, newest first."""
    rows = session.scalars(select(UtilityBill).order_by(UtilityBill.period_start, UtilityBill.id))
    previous: dict[str, UtilityBill] = {}
    found = []
    for bill in rows:
        before = previous.get(bill.series)
        previous[bill.series] = bill
        price = unit_price(bill)
        stored = {c.key: getattr(bill, c.key) for c in UtilityBill.__table__.columns}
        del stored["created_at"], stored["document_id"]
        found.append(
            stored
            | {
                "has_file": bill.has_file,
                "days": days(bill),
                "cost_per_day_cents": nearest(Fraction(bill.total_cents, days(bill))),
                "consumption_per_day_milli": nearest(Fraction(bill.consumption_milli, days(bill))),
                "unit_price_millicents": None if price is None else nearest(price * 1000),
                "change": compare(bill, before) if before else None,
            }
        )
    return found[::-1]


def check_overlap(session: Session, bill: UtilityBill) -> None:
    """The same days must not be billed twice. One shared day is normal between two bills."""
    others = session.scalars(
        select(UtilityBill).where(
            UtilityBill.utility == bill.utility
            if bill.utility
            else UtilityBill.custom_utility_id == bill.custom_utility_id,
            UtilityBill.period_start <= bill.period_end,
            UtilityBill.period_end >= bill.period_start,
        )
    )
    for other in others:
        shared = min(bill.period_end, other.period_end) - max(bill.period_start, other.period_start)
        if other.id != bill.id and (shared.days > 0 or bill.period_start == other.period_start):
            raise BillConflict(
                f"There is already a {bill.label} bill for "
                f"{other.period_start:%d/%m/%Y} to {other.period_end:%d/%m/%Y}."
            )


def store_document(session: Session, content: bytes, filename: str) -> Document:
    """The same PDF is kept once. The caller holds the import lock."""
    if not content.startswith(b"%PDF-"):
        raise BillConflict("The file is not a PDF.")
    sha256 = hashlib.sha256(content).hexdigest()
    document = session.scalar(select(Document).where(Document.sha256 == sha256))
    if document:
        if session.scalar(
            select(StatementImport.id).where(StatementImport.document_id == document.id)
        ):
            raise BillConflict("This file is a bank statement that has already been added.")
        return document
    statements.store_file(content, sha256)
    document = Document(
        sha256=sha256, source=DocumentSource.UPLOAD, filename=Path(filename).name[:255]
    )
    session.add(document)
    session.flush()
    return document


def release(session: Session, document: Document | None) -> str | None:
    """Delete a document no bill uses. Returns its hash, to delete the file after the commit."""
    if document is None:
        return None
    session.flush()
    if session.scalar(
        select(UtilityBill.id).where(UtilityBill.document_id == document.id).limit(1)
    ):
        return None
    session.delete(document)
    session.flush()
    return document.sha256


# Custom utilities

GROUP = "Utilities"


def check_custom(session: Session, bill: UtilityBill) -> None:
    """A custom utility's bills are in its own unit, and only one with a unit has bills."""
    if bill.custom_utility_id is None:
        return
    custom = session.get(CustomUtility, bill.custom_utility_id)
    if custom is None:
        raise BillConflict("This utility no longer exists.")
    if custom.unit is None:
        raise BillConflict(f"{custom.name} has no unit, so it keeps payments only, not bills.")
    if bill.unit is not custom.unit:
        raise BillConflict(f"{custom.name} bills are measured in {custom.unit}.")
    bill.custom_utility = custom


def bill_counts(session: Session) -> dict[int, int]:
    rows = session.execute(
        select(UtilityBill.custom_utility_id, func.count())
        .where(UtilityBill.custom_utility_id.is_not(None))
        .group_by(UtilityBill.custom_utility_id)
    )
    return {key: count for key, count in rows if key is not None}


def spending_category(session: Session, category_id: int | None, name: str) -> Category:
    """The category given, or a new one with this name inside the Utilities group."""
    if category_id is not None:
        category = session.get(Category, category_id)
        if category is None:
            raise BillConflict("This category does not exist.")
        if category.is_income:
            raise BillConflict("Choose a spending category, not an income one.")
        return category
    group = session.scalar(
        select(Category)
        .where(Category.name == GROUP, Category.parent_id.is_(None), ~Category.is_income)
        .limit(1)
    )
    same = select(Category).where(
        func.lower(Category.name) == name.lower(),
        Category.parent_id == group.id if group else Category.parent_id.is_(None),
    )
    if session.scalar(same.limit(1)):
        raise BillConflict(f"There is already a category called {name}. Choose it instead.")
    category = Category(name=name, parent=group, non_discretionary=True)
    session.add(category)
    session.flush()
    return category


def check_custom_utility(session: Session, custom: CustomUtility) -> None:
    """Names and categories are not shared, and a unit stays while bills use it."""
    with session.no_autoflush:
        clash = session.scalar(
            select(CustomUtility)
            .where(
                CustomUtility.id != (custom.id or 0),
                (func.lower(CustomUtility.name) == custom.name.lower())
                | (CustomUtility.category_id == custom.category_id),
            )
            .limit(1)
        )
    if clash:
        same_name = clash.name.lower() == custom.name.lower()
        raise BillConflict(
            f"There is already a utility called {clash.name}."
            if same_name
            else f"{clash.name} already shows this category."
        )
    if custom.id is None:
        return
    with session.no_autoflush:
        used = session.scalar(
            select(UtilityBill.unit).where(UtilityBill.custom_utility_id == custom.id).limit(1)
        )
    if used is not None and used is not custom.unit:
        raise BillConflict("Its bills use another unit. Delete them first to change the unit.")
