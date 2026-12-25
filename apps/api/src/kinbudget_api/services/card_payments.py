"""Payments from a bank account to a credit card.

The money shows up twice: as money out on the bank statement and as money in on the card
statement. Neither is spending, because the spending was counted when the card was charged. Both
sides are marked as transfers and tied together.

Pairing is automatic only when it is safe: the two amounts are equal, a few days apart, nothing
else on the other account could be the match, and either someone has already called one side a
transfer or a description says it is a card payment. Anything less certain is only suggested.
"""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from kinbudget_api.models import AccountType, Kind, PaymentMethod, Status, Transaction, Transfer
from kinbudget_api.services import ledger
from kinbudget_api.services.statements import ImportConflict

WINDOW = timedelta(days=5)
# Whole words, without accents, as ledger.normalise returns them.
WORDS = {
    "payment",
    "pagamento",
    "card",
    "cartao",
    "credit",
    "credito",
    "visa",
    "mastercard",
    "amex",
}


def _open(item: Transaction) -> bool:
    """Not yet paired, and not something the user has decided is an ordinary expense."""
    if item.card_payment or item.is_mirror:
        return False
    return item.status is not Status.CONFIRMED or item.kind is Kind.TRANSFER


def _sides(session: Session) -> tuple[list[Transaction], list[Transaction]]:
    rows = session.scalars(
        select(Transaction)
        .options(joinedload(Transaction.account))
        .where(Transaction.card_payment.is_(False), Transaction.is_mirror.is_(False))
        .order_by(Transaction.date, Transaction.id)
    )
    banks, cards = [], []
    for row in rows:
        if not _open(row):
            continue
        if row.account.type is AccountType.BANK and row.amount_cents < 0:
            if row.payment_method is not PaymentMethod.ATM:
                banks.append(row)
        elif row.account.type is AccountType.CREDIT and row.amount_cents > 0:
            cards.append(row)
    return banks, cards


def _near(bank: Transaction, card: Transaction) -> bool:
    return bank.amount_cents == -card.amount_cents and abs(bank.date - card.date) <= WINDOW


def _says_payment(item: Transaction) -> bool:
    return bool(WORDS & set(ledger.normalise(item.description).split()))


def _signal(bank: Transaction, card: Transaction) -> bool:
    return (
        bank.kind is Kind.TRANSFER
        or card.kind is Kind.TRANSFER
        or _says_payment(bank)
        or _says_payment(card)
    )


def suggestions(session: Session) -> list[tuple[Transaction, list[Transaction]]]:
    """Bank rows that a card statement row could be the other side of."""
    banks, cards = _sides(session)
    found = []
    for bank in banks:
        matching = [card for card in cards if _near(bank, card)]
        if matching:
            found.append((bank, matching))
    return found


def _join(session: Session, bank: Transaction, card: Transaction, status: Status) -> None:
    transfer = Transfer()
    session.add(transfer)
    session.flush()
    for side in (bank, card):
        side.card_payment = True
        side.transfer_id = transfer.id
        side.kind = Kind.TRANSFER
        side.status = status
        side.category_id, side.non_discretionary = None, False
    session.flush()


def auto_pair(session: Session) -> int:
    """Pair what is certain. Returns how many payments were paired."""
    found = suggestions(session)
    banks_for: dict[int, int] = {}
    for _bank, cards in found:
        for card in cards:
            banks_for[card.id] = banks_for.get(card.id, 0) + 1
    paired = 0
    for bank, cards in found:
        if len(cards) == 1 and banks_for[cards[0].id] == 1 and _signal(bank, cards[0]):
            _join(session, bank, cards[0], Status.AUTO)
            paired += 1
    return paired


def link(session: Session, bank: Transaction, card: Transaction) -> None:
    """The user says these two are one payment."""
    if bank.account.type is not AccountType.BANK or card.account.type is not AccountType.CREDIT:
        raise ImportConflict("Choose a bank payment and a credit card row.")
    if bank.card_payment or card.card_payment or bank.is_mirror or card.is_mirror:
        raise ImportConflict("One of these is already part of a transfer.")
    if bank.amount_cents >= 0 or bank.amount_cents != -card.amount_cents:
        raise ImportConflict("The two amounts must match: money out of the bank, in to the card.")
    if bank.payment_method is PaymentMethod.ATM:
        raise ImportConflict("A cash withdrawal is not a card payment.")
    _join(session, bank, card, Status.CONFIRMED)
