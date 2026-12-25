"""The accounting rules: classification, cash transfers and totals."""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import ColumnElement, case, func, select
from sqlalchemy.orm import Session

from kinbudget_api.models import (
    Account,
    AccountType,
    ImportStatus,
    Kind,
    MatchType,
    Merchant,
    PaymentMethod,
    Rule,
    StatementImport,
    Status,
    Transaction,
    Transfer,
)


def normalise(text: str) -> str:
    """Ignore case, accents and repeated spaces when matching descriptions."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(plain.split())


def account(session: Session, account_type: AccountType) -> Account:
    """The first account of this type: the only cash account, or the main bank account."""
    return session.scalars(
        select(Account).where(Account.type == account_type).order_by(Account.id).limit(1)
    ).one()


def bank_ids(session: Session) -> list[int]:
    return list(session.scalars(select(Account.id).where(Account.type == AccountType.BANK)))


def statement_ids(session: Session) -> list[int]:
    """Accounts whose balance comes from statements: banks and credit cards."""
    kinds = (AccountType.BANK, AccountType.CREDIT)
    return list(session.scalars(select(Account.id).where(Account.type.in_(kinds))))


def merchant_named(session: Session, name: str) -> Merchant | None:
    name = " ".join(name.split())
    if not name:
        return None
    found = session.scalar(select(Merchant).where(func.lower(Merchant.name) == name.lower()))
    if not found:
        found = Merchant(name=name)
        session.add(found)
        session.flush()
    return found


# --- Rules -------------------------------------------------------------------------------------


def rule_matches(match_type: MatchType, pattern: str, description: str) -> bool:
    wanted, text = normalise(pattern), normalise(description)
    if not wanted:
        return False
    if match_type is MatchType.EXACT:
        return text == wanted
    if match_type is MatchType.STARTS_WITH:
        return text.startswith(wanted)
    return wanted in text


def ordered_rules(session: Session) -> list[Rule]:
    return list(session.scalars(select(Rule).order_by(Rule.priority, Rule.id)))


def default_kind(amount_cents: int, account_type: AccountType = AccountType.BANK) -> Kind:
    """Money in is income, except on a credit card, where it is a refund or a payment.

    A payment to the card is marked as a transfer. Until then it is a positive expense, which
    never inflates income.
    """
    if amount_cents < 0:
        return Kind.EXPENSE
    return Kind.EXPENSE if account_type is AccountType.CREDIT else Kind.INCOME


@dataclass
class Classification:
    kind: Kind
    payment_method: PaymentMethod | None = None
    merchant_id: int | None = None
    category_id: int | None = None
    non_discretionary: bool = False
    status: Status = Status.UNCLASSIFIED


def classify(
    description: str,
    amount_cents: int,
    rules: Iterable[Rule],
    account_type: AccountType = AccountType.BANK,
) -> Classification:
    """Run rules in order. Each fills only the fields that no earlier rule has set."""
    kind: Kind | None = None
    result = Classification(kind=default_kind(amount_cents, account_type))
    for rule in rules:
        if not rule_matches(rule.match_type, rule.pattern, description):
            continue
        kind = kind or rule.kind
        result.payment_method = result.payment_method or rule.payment_method
        result.merchant_id = result.merchant_id or rule.merchant_id
        if result.category_id is None and rule.category is not None:
            result.category_id = rule.category.id
            result.non_discretionary = rule.category.non_discretionary
    result.kind = kind or result.kind
    if result.kind is Kind.TRANSFER:
        result.category_id, result.non_discretionary = None, False
    if result.category_id is not None or result.kind is Kind.TRANSFER:
        result.status = Status.AUTO
    return result


def apply_rules(session: Session, transactions: Iterable[Transaction]) -> int:
    """Reclassify everything the user has not confirmed. Returns how many rows changed."""
    rules, changed = ordered_rules(session), 0
    for transaction in transactions:
        if (
            transaction.status is Status.CONFIRMED
            or not transaction.is_imported
            or transaction.card_payment
        ):
            continue
        new = classify(
            transaction.description, transaction.amount_cents, rules, transaction.account.type
        )
        before = {name: getattr(transaction, name) for name in new.__dict__}
        if before == new.__dict__:
            continue
        for name, value in new.__dict__.items():
            setattr(transaction, name, value)
        sync_cash_side(session, transaction)
        changed += 1
    return changed


def suggest_pattern(description: str) -> str:
    """Drop the reference numbers banks append, so the rule matches the next purchase too."""
    words = description.split()
    while len(words) > 1 and re.search(r"\d", words[-1]):
        words.pop()
    return " ".join(words)


# --- Cash transfers ----------------------------------------------------------------------------


def sync_cash_side(session: Session, transaction: Transaction) -> None:
    """Keep the cash account in step with ATM movements.

    A bank transaction of kind transfer and method atm has a mirror in the cash account with the
    opposite amount. Any other transaction has none.
    """
    if transaction.card_payment:
        return  # paired with a card, not with cash
    session.flush()
    mirror = mirror_of(session, transaction)
    wanted = (
        transaction.kind is Kind.TRANSFER
        and transaction.payment_method is PaymentMethod.ATM
        and transaction.account_id in bank_ids(session)
    )
    if not wanted:
        if mirror is not None:
            transfer_id = transaction.transfer_id
            session.delete(mirror)
            transaction.transfer_id = None
            session.flush()
            session.delete(session.get_one(Transfer, transfer_id))
        return
    if mirror is None:
        transfer = Transfer()
        session.add(transfer)
        session.flush()
        transaction.transfer_id = transfer.id
        mirror = Transaction(
            account_id=account(session, AccountType.CASH).id,
            kind=Kind.TRANSFER,
            status=Status.CONFIRMED,
            payment_method=PaymentMethod.ATM,
            transfer_id=transfer.id,
            is_mirror=True,
            non_discretionary=False,
            recurring=False,
            keep_separate=False,
            notes="",
        )
        session.add(mirror)
    mirror.date = transaction.date
    mirror.amount_cents = -transaction.amount_cents
    mirror.description = transaction.description
    session.flush()


def mirror_of(session: Session, transaction: Transaction) -> Transaction | None:
    if transaction.transfer_id is None:
        return None
    return session.scalar(
        select(Transaction).where(
            Transaction.transfer_id == transaction.transfer_id, Transaction.is_mirror
        )
    )


def unlink_card_payment(session: Session, transaction: Transaction, reset_self: bool) -> None:
    """Break up a card payment. The other side goes back to an ordinary, unreviewed row.

    Otherwise it would stay a transfer and hide real money from the totals.
    """
    if not transaction.card_payment:
        return
    transfer_id = transaction.transfer_id
    sides = list(
        session.scalars(
            select(Transaction).where(
                Transaction.transfer_id == transfer_id, Transaction.card_payment.is_(True)
            )
        )
    )
    for side in sides:
        side.card_payment, side.transfer_id = False, None
    session.flush()
    if transfer_id is not None:
        session.delete(session.get_one(Transfer, transfer_id))
    for side in sides:
        if side is transaction and not reset_self:
            continue
        side.kind = default_kind(side.amount_cents, side.account.type)
        side.status = Status.UNCLASSIFIED
        apply_rules(session, [side])
    session.flush()


def delete_transaction(session: Session, transaction: Transaction) -> None:
    unlink_card_payment(session, transaction, reset_self=False)
    # Removes any cash side.
    transaction.kind = default_kind(transaction.amount_cents, transaction.account.type)
    sync_cash_side(session, transaction)
    session.delete(transaction)
    session.flush()


# --- Totals ------------------------------------------------------------------------------------


@dataclass
class Totals:
    spending_cents: int
    income_cents: int


def totals(session: Session, *filters: ColumnElement[bool]) -> Totals:
    """Spending is kind=expense only. Refunds are positive expenses, so they reduce it."""
    amount = Transaction.amount_cents
    spending, income = session.execute(
        select(
            func.coalesce(func.sum(case((Transaction.kind == Kind.EXPENSE, -amount), else_=0)), 0),
            func.coalesce(func.sum(case((Transaction.kind == Kind.INCOME, amount), else_=0)), 0),
        ).where(*filters)
    ).one()
    return Totals(int(spending), int(income))


def latest_committed(session: Session, account_id: int | None = None) -> StatementImport | None:
    """The newest committed statement, of one account or of any."""
    query = select(StatementImport).where(StatementImport.status == ImportStatus.COMMITTED)
    if account_id is not None:
        query = query.where(StatementImport.account_id == account_id)
    return session.scalar(query.order_by(StatementImport.period_end.desc()).limit(1))


def balance_parts(session: Session, target: Account) -> tuple[int | None, int]:
    """The balance as a starting point plus what happened since.

    Cash: the starting cash plus every movement. Bank: the last closing balance plus entries typed
    in after the statement ended. Without a committed statement the bank has no starting point.
    """
    moves = select(func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
        Transaction.account_id == target.id
    )
    if target.type is AccountType.CASH:
        return target.opening_cents, int(session.scalar(moves) or 0)
    latest = latest_committed(session, target.id)
    if latest is None or latest.closing_cents is None or latest.period_end is None:
        return None, 0
    later = session.scalar(
        moves.where(Transaction.statement_line_id.is_(None), Transaction.date > latest.period_end)
    )
    return latest.closing_cents, int(later or 0)


def balance(session: Session, target: Account) -> int | None:
    base, movements = balance_parts(session, target)
    return None if base is None else base + movements
