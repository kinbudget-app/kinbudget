"""The ledger: accounts, categories, merchants, rules, transactions and budget plans."""

import datetime as dt
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from kinbudget_api.models.base import Base, Created, text_enum


class AccountType(StrEnum):
    BANK = "bank"
    CASH = "cash"
    CREDIT = "credit"  # a credit card: a negative balance is money owed


class Kind(StrEnum):
    EXPENSE = "expense"
    INCOME = "income"
    TRANSFER = "transfer"


class PaymentMethod(StrEnum):
    DEBIT_CARD = "debit_card"
    MB_WAY = "mb_way"
    DIRECT_DEBIT = "direct_debit"
    BANK_TRANSFER = "bank_transfer"
    ATM = "atm"
    CASH = "cash"


class Status(StrEnum):
    UNCLASSIFIED = "unclassified"
    AUTO = "auto"
    CONFIRMED = "confirmed"


class MatchType(StrEnum):
    CONTAINS = "contains"
    STARTS_WITH = "starts_with"
    EXACT = "exact"


class Account(Base):
    __tablename__ = "accounts"
    # Any number of bank accounts, but one cash account.
    __table_args__ = (
        Index("uq_accounts_one_cash", "type", unique=True, postgresql_where=text("type = 'cash'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[AccountType] = mapped_column(text_enum(AccountType, "type"))
    name: Mapped[str] = mapped_column(String(100))
    # Cash only. The bank balance always comes from its statements.
    opening_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    # The CSV column mapping last used for this account, offered again with the next file.
    csv_profile: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))
    # Spending that is hard to avoid (rent, utilities, groceries). The opposite is discretionary.
    non_discretionary: Mapped[bool] = mapped_column(default=False)
    # Income groups are not envelopes: nothing is planned or spent from them.
    is_income: Mapped[bool] = mapped_column(default=False)

    parent: Mapped["Category | None"] = relationship(remote_side=[id])


class Merchant(Base):
    __tablename__ = "merchants"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)


class Rule(Created, Base):
    """Fills in fields for matching transactions. Empty fields are left for later rules."""

    __tablename__ = "rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    priority: Mapped[int] = mapped_column(default=100)  # lower runs first
    match_type: Mapped[MatchType] = mapped_column(text_enum(MatchType, "match_type"))
    pattern: Mapped[str] = mapped_column(String(300))
    kind: Mapped[Kind | None] = mapped_column(text_enum(Kind, "kind"))
    payment_method: Mapped[PaymentMethod | None] = mapped_column(
        text_enum(PaymentMethod, "payment_method")
    )
    merchant_id: Mapped[int | None] = mapped_column(ForeignKey("merchants.id"))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))

    merchant: Mapped[Merchant | None] = relationship()
    category: Mapped[Category | None] = relationship()


class Allocation(Created, Base):
    """Money planned for one envelope (category) in one month. No row means nothing planned."""

    __tablename__ = "allocations"
    __table_args__ = (
        UniqueConstraint("category_id", "month"),
        CheckConstraint("amount_cents > 0", name="amount_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
    month: Mapped[str] = mapped_column(String(7))  # "2026-03"
    amount_cents: Mapped[int] = mapped_column(BigInteger)


class Transfer(Created, Base):
    __tablename__ = "transfers"

    id: Mapped[int] = mapped_column(primary_key=True)


class Transaction(Created, Base):
    __tablename__ = "transactions"
    __table_args__ = (CheckConstraint("amount_cents <> 0", name="amount_not_zero"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    date: Mapped[dt.date] = mapped_column(index=True)
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    description: Mapped[str] = mapped_column(String(300))
    kind: Mapped[Kind] = mapped_column(text_enum(Kind, "kind"))
    status: Mapped[Status] = mapped_column(text_enum(Status, "status"), default=Status.UNCLASSIFIED)
    payment_method: Mapped[PaymentMethod | None] = mapped_column(
        text_enum(PaymentMethod, "payment_method")
    )
    merchant_id: Mapped[int | None] = mapped_column(ForeignKey("merchants.id"))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), index=True)
    non_discretionary: Mapped[bool] = mapped_column(default=False)
    recurring: Mapped[bool] = mapped_column(default=False)
    notes: Mapped[str] = mapped_column(default="")

    # Set for imported rows. Manual entries and cash mirrors have none.
    statement_line_id: Mapped[int | None] = mapped_column(
        ForeignKey("statement_lines.id"), unique=True
    )
    transfer_id: Mapped[int | None] = mapped_column(ForeignKey("transfers.id"), index=True)
    # The cash side of an ATM movement. Follows its bank transaction and is never edited directly.
    is_mirror: Mapped[bool] = mapped_column(default=False)
    # Set when the user says a manual entry is not the same as any imported row.
    keep_separate: Mapped[bool] = mapped_column(default=False)
    # One side of a payment from a bank account to a credit card. The other side shares transfer_id.
    # Both are transfers: the spending was counted when the card was charged.
    card_payment: Mapped[bool] = mapped_column(default=False)

    account: Mapped[Account] = relationship()
    merchant: Mapped[Merchant | None] = relationship()
    category: Mapped[Category | None] = relationship()

    @property
    def is_imported(self) -> bool:
        return self.statement_line_id is not None
