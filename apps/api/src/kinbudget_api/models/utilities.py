"""Utility bills: what was used and paid for electricity, water, gas and utilities people add."""

from datetime import date
from enum import StrEnum

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from kinbudget_api.models.base import Base, Created, text_enum
from kinbudget_api.models.documents import Document
from kinbudget_api.models.ledger import Category


class Utility(StrEnum):
    ELECTRICITY = "electricity"
    WATER = "water"
    GAS = "gas"


class Unit(StrEnum):
    KWH = "kwh"
    M3 = "m3"
    LITRE = "l"
    KG = "kg"


class CustomUtility(Created, Base):
    """A utility the household adds, such as heating oil, bottled gas or waste collection.

    Its payments are the transactions in its category. With a unit it also keeps bills.
    """

    __tablename__ = "custom_utilities"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), unique=True)
    unit: Mapped[Unit | None] = mapped_column(text_enum(Unit, "unit"))

    category: Mapped[Category] = relationship()


class UtilityBill(Created, Base):
    """What a bill says. It never counts as spending: the bank transaction does."""

    __tablename__ = "utility_bills"
    __table_args__ = (
        CheckConstraint("period_end >= period_start", name="period_in_order"),
        CheckConstraint("consumption_milli >= 0", name="consumption_not_negative"),
        CheckConstraint("(utility IS NULL) <> (custom_utility_id IS NULL)", name="one_utility"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # One of these two: a built-in utility, or one the household added.
    utility: Mapped[Utility | None] = mapped_column(text_enum(Utility, "utility"), index=True)
    custom_utility_id: Mapped[int | None] = mapped_column(
        ForeignKey("custom_utilities.id"), index=True
    )
    provider: Mapped[str] = mapped_column(String(100))
    period_start: Mapped[date]
    period_end: Mapped[date]  # the last day billed
    # Thousandths of a unit, so that no floats are needed.
    consumption_milli: Mapped[int] = mapped_column(BigInteger)
    unit: Mapped[Unit] = mapped_column(text_enum(Unit, "unit"))
    total_cents: Mapped[int] = mapped_column(BigInteger)
    energy_cents: Mapped[int | None] = mapped_column(BigInteger)
    fixed_cents: Mapped[int | None] = mapped_column(BigInteger)
    tax_cents: Mapped[int | None] = mapped_column(BigInteger)
    estimated: Mapped[bool] = mapped_column(default=False)
    notes: Mapped[str] = mapped_column(default="")
    # A combined invoice gives two bills with the same document.
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"), index=True)

    document: Mapped[Document | None] = relationship()
    custom_utility: Mapped[CustomUtility | None] = relationship()

    @property
    def has_file(self) -> bool:
        return self.document_id is not None

    @property
    def series(self) -> str:
        """Bills in the same series are compared with each other."""
        return self.utility or f"custom-{self.custom_utility_id}"

    @property
    def label(self) -> str:
        if self.custom_utility:
            return self.custom_utility.name
        return str(self.utility)
