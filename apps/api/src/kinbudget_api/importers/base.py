"""Shared statement types and the balance check every importer must pass."""

from dataclasses import dataclass, field
from datetime import date
from typing import Protocol


class StatementError(ValueError):
    """The file is not a statement this importer can read."""


@dataclass(frozen=True)
class ParsedLine:
    page: int
    row: int
    booking_date: date
    value_date: date
    description: str
    amount_cents: int
    balance_cents: int


@dataclass(frozen=True)
class ParsedHold:
    """A pending card hold. Information only: never part of any total."""

    booking_date: date
    value_date: date
    description: str
    amount_cents: int


@dataclass
class ParsedStatement:
    number: str | None
    period_start: date | None
    period_end: date | None
    opening_cents: int | None
    closing_cents: int | None
    lines: list[ParsedLine] = field(default_factory=list)
    holds: list[ParsedHold] = field(default_factory=list)
    unreadable_rows: int = 0


def reconcile(statement: ParsedStatement) -> list[str]:
    """Return every reason the statement cannot be trusted. Empty means it reconciles."""
    problems: list[str] = []
    if statement.number is None:
        problems.append("Statement number not found.")
    if statement.period_start is None or statement.period_end is None:
        problems.append("Statement period not found.")
    if statement.unreadable_rows:
        problems.append(f"{statement.unreadable_rows} row(s) could not be read.")
    if statement.closing_cents is None:
        problems.append("Closing balance not found.")
    if statement.opening_cents is None:
        problems.append("Opening balance not found.")
        return problems

    balance = statement.opening_cents
    for line in statement.lines:
        if balance + line.amount_cents != line.balance_cents:
            problems.append(f"Balance does not add up on page {line.page}, row {line.row}.")
        balance = line.balance_cents
        if statement.period_start and statement.period_end:
            if not statement.period_start <= line.booking_date <= statement.period_end:
                problems.append(f"Date outside the period on page {line.page}, row {line.row}.")
    if statement.closing_cents is not None and balance != statement.closing_cents:
        problems.append("The last balance does not match the closing balance.")
    return problems


class StatementImporter(Protocol):
    name: str
    version: int
    currency: str  # the ISO code its statements are in

    def parse(self, pdf: bytes) -> ParsedStatement:
        """Read the PDF. Raises StatementError if it is not this bank's statement."""
        ...
