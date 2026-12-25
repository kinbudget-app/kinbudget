"""Transactions: the list and its CSV export, edits, and the two review queues.

The review queues are entries typed in by hand that a statement has since reported (matches), and
payments to a credit card that appear on both the bank and the card statement (card payments).
"""

import csv
import datetime as dt
import io
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.orm import Session, joinedload

from kinbudget_api.db import Db
from kinbudget_api.models import (
    Account,
    AccountType,
    Category,
    Kind,
    Merchant,
    PaymentMethod,
    Status,
    Transaction,
)
from kinbudget_api.routers.common import PRIVATE, found, transaction_out
from kinbudget_api.schemas import (
    BulkUpdate,
    CardPaymentLink,
    CardPaymentOut,
    MatchOut,
    MergeIn,
    TransactionCreate,
    TransactionOut,
    TransactionPage,
    TransactionUpdate,
)
from kinbudget_api.services import card_payments, ledger, statements

router = APIRouter(prefix="/api", tags=["transactions"])

# What the bank reported. It is never edited on an imported row.
BANK_FACTS = {"date", "amount_cents", "description"}
# Fields that may be left out of an update, but not set to null.
NOT_EMPTY = BANK_FACTS | {"kind", "non_discretionary", "recurring", "notes"}


# --- Filters shared by the list and the export -------------------------------------------------


@dataclass
class TransactionFilters:
    """The query string of the transaction list. FastAPI fills it from the request."""

    start: dt.date | None = None
    end: dt.date | None = None
    account: AccountType | None = None
    account_id: int | None = None
    kind: Kind | None = None
    status: Status | None = None
    payment_method: PaymentMethod | None = None
    category_id: int | None = None
    uncategorised: bool = False
    q: Annotated[str, Query(max_length=100)] = ""

    def where(self) -> list[ColumnElement[bool]]:
        """The filters as SQL conditions, all of which must hold."""
        found: list[ColumnElement[bool]] = []
        if self.start:
            found.append(Transaction.date >= self.start)
        if self.end:
            found.append(Transaction.date <= self.end)
        if self.account:
            of_type = select(Account.id).where(Account.type == self.account)
            found.append(Transaction.account_id.in_(of_type))
        if self.account_id:
            found.append(Transaction.account_id == self.account_id)
        if self.kind:
            found.append(Transaction.kind == self.kind)
        if self.status:
            found.append(Transaction.status == self.status)
        if self.payment_method:
            found.append(Transaction.payment_method == self.payment_method)
        if self.uncategorised:
            # A transfer never has a category, so it is not waiting for one.
            found += [Transaction.category_id.is_(None), Transaction.kind != Kind.TRANSFER]
        if self.category_id:
            children = select(Category.id).where(Category.parent_id == self.category_id)
            found.append(
                or_(
                    Transaction.category_id == self.category_id,
                    Transaction.category_id.in_(children),
                )
            )
        if text := self.q.strip():
            found.append(
                or_(
                    Transaction.description.icontains(text, autoescape=True),
                    Transaction.notes.icontains(text, autoescape=True),
                    Transaction.merchant.has(Merchant.name.icontains(text, autoescape=True)),
                )
            )
        return found


Filters = Annotated[TransactionFilters, Depends()]


def _with_names(query: Select[Transaction]) -> Select[Transaction]:
    """Load the account and merchant in the same query, as every row shows them."""
    return query.options(joinedload(Transaction.account), joinedload(Transaction.merchant))


# --- List and export ---------------------------------------------------------------------------


@router.get("/transactions")
def list_transactions(
    session: Db,
    filters: Filters,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> TransactionPage:
    """One page, newest first, with totals over every matching row (not only this page)."""
    where = filters.where()
    sums = ledger.totals(session, *where)
    rows = session.scalars(
        _with_names(select(Transaction).where(*where))
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    return TransactionPage(
        items=[transaction_out(row) for row in rows],
        total=session.scalar(select(func.count()).select_from(Transaction).where(*where)) or 0,
        spending_cents=sums.spending_cents,
        income_cents=sums.income_cents,
    )


EXPORT_COLUMNS = [
    "date",
    "account",
    "description",
    "amount",
    "kind",
    "status",
    "payment_method",
    "merchant",
    "category",
    "non_discretionary",
    "recurring",
    "notes",
]


def _spreadsheet_safe(text: str) -> str:
    """Stop a spreadsheet from running a description that starts like a formula."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _plain_amount(cents: int) -> str:
    """Cents as "-12.34": a dot and no symbol, which every spreadsheet reads."""
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def _category_labels(session: Session) -> dict[int, str]:
    """Each category as "Group > Category", or just its name for a group."""
    categories = {c.id: c for c in session.scalars(select(Category))}
    labels = {}
    for item in categories.values():
        parent = categories.get(item.parent_id) if item.parent_id else None
        labels[item.id] = f"{parent.name} > {item.name}" if parent else item.name
    return labels


def _export_row(item: Transaction, labels: dict[int, str]) -> list[str]:
    safe = _spreadsheet_safe
    return [
        item.date.isoformat(),
        safe(item.account.name),
        safe(item.description),
        _plain_amount(item.amount_cents),
        item.kind.value,
        item.status.value,
        item.payment_method.value if item.payment_method else "",
        safe(item.merchant.name) if item.merchant else "",
        safe(labels.get(item.category_id, "")) if item.category_id else "",
        "yes" if item.non_discretionary else "no",
        "yes" if item.recurring else "no",
        safe(" ".join(item.notes.splitlines())),
    ]


@router.get("/export/transactions.csv")
def export_transactions(session: Db, filters: Filters) -> StreamingResponse:
    """The same filters as the list, oldest first, as a CSV any spreadsheet opens."""
    labels = _category_labels(session)
    # Read everything first: the database session is closed before a streamed response ends.
    rows = list(
        session.scalars(
            _with_names(select(Transaction).where(*filters.where())).order_by(
                Transaction.date, Transaction.id
            )
        )
    )

    def lines() -> Iterator[str]:
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\r\n")

        def line(values: list[str]) -> str:
            out.seek(0)
            out.truncate()
            writer.writerow(values)
            return out.getvalue()

        yield "\ufeff" + line(EXPORT_COLUMNS)  # the byte order mark makes Excel read accents
        for item in rows:
            yield line(_export_row(item, labels))

    return StreamingResponse(
        lines(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="kinbudget-transactions.csv"'}
        | PRIVATE,
    )


# --- Create, edit, delete ----------------------------------------------------------------------


def _not_mirror(item: Transaction) -> None:
    """The cash side of a withdrawal follows the bank side and is never edited on its own."""
    if item.is_mirror:
        raise HTTPException(409, "This is the cash side of a withdrawal. Edit the bank side.")


def _validate(item: Transaction) -> None:
    """Rules every transaction keeps, whoever wrote it. A transfer never has a category."""
    if item.amount_cents == 0:
        raise HTTPException(422, "The amount cannot be zero.")
    if item.kind is Kind.INCOME and item.amount_cents < 0:
        raise HTTPException(422, "Income must be a positive amount.")
    if item.kind is Kind.TRANSFER:
        item.category_id, item.non_discretionary = None, False


def _change(session: Session, item: Transaction, body: TransactionUpdate) -> None:
    """Apply an edit. Whatever the user saves is confirmed, so rules leave it alone afterwards."""
    values: dict[str, Any] = body.model_dump(exclude_unset=True)
    _not_mirror(item)
    if item.is_imported and BANK_FACTS & values.keys():
        raise HTTPException(409, "The bank's date, amount and description cannot be changed.")
    if empty := [name for name in NOT_EMPTY & values.keys() if values[name] is None]:
        raise HTTPException(422, f"{empty[0]} cannot be empty.")

    if "merchant" in values:
        merchant = ledger.merchant_named(session, values.pop("merchant") or "")
        item.merchant_id = merchant.id if merchant else None
    if values.get("category_id") is not None:
        # A new category brings its own non-discretionary flag, unless the edit sets one.
        category = found(session, Category, values["category_id"])
        if values.get("non_discretionary") is None and category.id != item.category_id:
            values["non_discretionary"] = category.non_discretionary
    for name, value in values.items():
        setattr(item, name, value)
    _validate(item)
    item.status = Status.CONFIRMED
    if item.card_payment and item.kind is not Kind.TRANSFER:
        ledger.unlink_card_payment(session, item, reset_self=False)  # the user says it is not
    ledger.sync_cash_side(session, item)
    card_payments.auto_pair(session)
    session.refresh(item)


@router.post("/transactions", status_code=201)
def create_transaction(body: TransactionCreate, session: Db) -> TransactionOut:
    """An entry typed in by hand, such as cash spending. It starts confirmed."""
    target = found(session, Account, body.account_id) if body.account_id else None
    if target and target.type is not body.account:
        raise HTTPException(422, "The account does not match its type.")
    target = target or ledger.account(session, body.account)
    values = body.model_dump(exclude={"account", "account_id", "merchant", "non_discretionary"})
    if body.account is AccountType.CASH:
        if body.kind is Kind.TRANSFER:
            raise HTTPException(422, "Enter withdrawals and deposits on the bank account.")
        values["payment_method"] = PaymentMethod.CASH
    category = found(session, Category, body.category_id) if body.category_id else None
    merchant = ledger.merchant_named(session, body.merchant)
    non_discretionary = (
        body.non_discretionary
        if body.non_discretionary is not None
        else bool(category and category.non_discretionary)
    )
    item = Transaction(
        **values,
        account_id=target.id,
        merchant_id=merchant.id if merchant else None,
        non_discretionary=non_discretionary,
        status=Status.CONFIRMED,
        is_mirror=False,
        keep_separate=False,
    )
    _validate(item)
    session.add(item)
    ledger.sync_cash_side(session, item)
    session.refresh(item)
    return transaction_out(item)


@router.post("/transactions/bulk")
def bulk_update(body: BulkUpdate, session: Db) -> list[TransactionOut]:
    """The same change on several rows, such as one category for a selection."""
    items = [found(session, Transaction, key) for key in dict.fromkeys(body.ids)]
    for item in items:
        _change(session, item, body.changes)
    return [transaction_out(item) for item in items]


@router.patch("/transactions/{transaction_id}")
def update_transaction(transaction_id: int, body: TransactionUpdate, session: Db) -> TransactionOut:
    item = found(session, Transaction, transaction_id)
    _change(session, item, body)
    return transaction_out(item)


@router.delete("/transactions/{transaction_id}", status_code=204)
def delete_transaction(transaction_id: int, session: Db) -> None:
    """Only entries typed in by hand. A statement's rows go when the statement is reverted."""
    item = found(session, Transaction, transaction_id)
    if item.is_imported:
        raise HTTPException(409, "Bank transactions are removed by reverting their statement.")
    _not_mirror(item)
    ledger.delete_transaction(session, item)


# --- Review: hand-typed entries a statement has since reported ---------------------------------


@router.get("/matches")
def matches(session: Db) -> list[MatchOut]:
    return [
        MatchOut(
            manual=transaction_out(manual), candidates=[transaction_out(c) for c in candidates]
        )
        for manual, candidates in statements.possible_matches(session)
    ]


@router.post("/matches/merge")
def merge(body: MergeIn, session: Db) -> TransactionOut:
    """Keep the bank's row, with what the user typed on the hand-entered one."""
    imported = found(session, Transaction, body.imported_id)
    statements.merge(session, found(session, Transaction, body.manual_id), imported)
    session.refresh(imported)
    return transaction_out(imported)


@router.post("/matches/{transaction_id}/keep", status_code=204)
def keep_separate(transaction_id: int, session: Db) -> None:
    """The user says this hand-typed entry is not on any statement. Stop suggesting matches."""
    found(session, Transaction, transaction_id).keep_separate = True


# --- Review: payments to a credit card ---------------------------------------------------------


@router.get("/card-payments")
def card_payment_suggestions(session: Db) -> list[CardPaymentOut]:
    """Bank payments that a card row could be the other side of, and that are not yet paired."""
    return [
        CardPaymentOut(
            payment=transaction_out(bank), candidates=[transaction_out(c) for c in cards]
        )
        for bank, cards in card_payments.suggestions(session)
    ]


@router.post("/card-payments", status_code=201)
def link_card_payment(body: CardPaymentLink, session: Db) -> TransactionOut:
    bank = found(session, Transaction, body.bank_id)
    card_payments.link(session, bank, found(session, Transaction, body.card_id))
    session.refresh(bank)
    return transaction_out(bank)


@router.delete("/card-payments/{transaction_id}", status_code=204)
def unlink_card_payment(transaction_id: int, session: Db) -> None:
    """Undo a pairing from either side. Both rows go back to being unreviewed."""
    item = found(session, Transaction, transaction_id)
    if not item.card_payment:
        raise HTTPException(409, "This is not a card payment.")
    ledger.unlink_card_payment(session, item, reset_self=True)
