"""Bank statements as CSV files.

Banks name and order their columns differently, so the user says which column is which. The
mapping is saved with the account and offered again for the next file. A CSV has no printed
closing balance to check against, so the user types the opening and closing balance from the bank
(unless the file has a balance column). The rows must add up to the difference: the same rule as
for a PDF.
"""

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, Field

from kinbudget_api.importers.base import ParsedLine, ParsedStatement, StatementError
from kinbudget_api.money import DEFAULT_CURRENCY, currencies_written_as

IMPORTER = "csv"
VERSION = 1
MAX_ROWS = 20_000
DELIMITERS = [",", ";", "\t", "|"]
DATE_FORMATS = ["%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y", "%d.%m.%Y", "%Y/%m/%d", "%d/%m/%y"]


class CsvMapping(BaseModel):
    """Which column holds what. Columns are counted from 0."""

    delimiter: Literal[",", ";", "\t", "|"] = ","
    has_header: bool = True
    date: int = Field(ge=0, le=200)
    value_date: int | None = Field(None, ge=0, le=200)
    description: list[int] = Field(min_length=1, max_length=5)
    # "amount": one signed column. "split": a column for money out and one for money in.
    amounts: Literal["amount", "split"] = "amount"
    amount: int | None = Field(None, ge=0, le=200)
    debit: int | None = Field(None, ge=0, le=200)
    credit: int | None = Field(None, ge=0, le=200)
    balance: int | None = Field(None, ge=0, le=200)
    date_format: str = "%d/%m/%Y"
    decimal: Literal[",", "."] = ","
    # Some exports (card statements) show spending as positive numbers.
    negate: bool = False


class CsvPreview(BaseModel):
    delimiter: str
    columns: list[str]
    rows: list[list[str]]
    row_count: int
    guess: CsvMapping | None


def decode(content: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise StatementError("The file is not readable text.")  # pragma: no cover  (cp1252 maps all)


def detect_delimiter(text: str) -> str:
    sample = [line for line in text.splitlines()[:20] if line.strip()]
    if not sample:
        raise StatementError("The file is empty.")
    best, score = ",", -1
    for candidate in DELIMITERS:
        counts = [len(next(csv.reader([line], delimiter=candidate))) for line in sample]
        # A delimiter is plausible when it splits every line into the same, more than one, parts.
        value = counts[0] if len(set(counts)) == 1 and counts[0] > 1 else 0
        if value > score:
            best, score = candidate, value
    return best


def read_rows(content: bytes, delimiter: str | None = None) -> tuple[str, list[list[str]]]:
    text = decode(content)
    if "\x00" in text:
        raise StatementError("This is not a CSV file.")
    delimiter = delimiter or detect_delimiter(text)
    rows = [
        [cell.strip() for cell in row]
        for row in csv.reader(io.StringIO(text), delimiter=delimiter)
        if any(cell.strip() for cell in row)
    ]
    if not rows:
        raise StatementError("The file is empty.")
    if len(rows) > MAX_ROWS:
        raise StatementError(f"The file has more than {MAX_ROWS} rows.")
    return delimiter, rows


_WORDS: dict[str, tuple[str, ...]] = {
    "date": ("date", "data mov", "data", "booking", "posted"),
    "value_date": ("value date", "data valor", "valor date", "effective"),
    "description": ("description", "descri", "details", "memo", "payee", "narrative", "text"),
    "amount": ("amount", "montante", "valor", "importe", "value"),
    "debit": ("debit", "débito", "debito", "withdrawal", "out"),
    "credit": ("credit", "crédito", "credito", "deposit", "in"),
    "balance": ("balance", "saldo"),
}


def _find(headers: list[str], key: str, taken: set[int]) -> int | None:
    lowered = [h.casefold() for h in headers]
    for word in _WORDS[key]:
        for index, header in enumerate(lowered):
            if index not in taken and word in header:
                return index
    return None


def _guess_format(cells: list[str]) -> str | None:
    for fmt in DATE_FORMATS:
        try:
            for cell in cells:
                datetime.strptime(cell, fmt)  # noqa: DTZ007
        except ValueError:
            continue
        return fmt
    return None


def _guess_decimal(cells: list[str]) -> Literal[",", "."]:
    comma = sum(bool(re.search(r",\d{1,2}$", c)) for c in cells)
    dot = sum(bool(re.search(r"\.\d{1,2}$", c)) for c in cells)
    return "," if comma > dot else "."


def guess_mapping(delimiter: str, rows: list[list[str]]) -> CsvMapping | None:
    """A starting point from the header names and the first rows. None if nothing fits."""
    headers, body = rows[0], rows[1:]
    if not body:
        return None
    taken: set[int] = set()
    found: dict[str, int | None] = {}
    for key in ("value_date", "date", "balance", "debit", "credit", "amount", "description"):
        index = _find(headers, key, taken)
        if index is not None:
            taken.add(index)
        found[key] = index
    if found["date"] is None or found["description"] is None:
        return None
    column = found["date"]
    fmt = _guess_format([r[column] for r in body[:5] if len(r) > column])
    if fmt is None:
        return None
    split = found["amount"] is None and found["debit"] is not None and found["credit"] is not None
    money = [
        r[i]
        for r in body[:10]
        for i in (found["amount"], found["debit"], found["credit"])
        if i is not None and i < len(r) and r[i]
    ]
    if found["amount"] is None and not split:
        return None
    return CsvMapping(
        delimiter=delimiter,  # type: ignore[arg-type]
        date=column,
        value_date=found["value_date"],
        description=[found["description"]],
        amounts="split" if split else "amount",
        amount=found["amount"],
        debit=found["debit"] if split else None,
        credit=found["credit"] if split else None,
        balance=found["balance"],
        date_format=fmt,
        decimal=_guess_decimal(money),
    )


def preview(content: bytes) -> CsvPreview:
    delimiter, rows = read_rows(content)
    width = max(len(r) for r in rows[:50])
    first = rows[0]
    columns = [first[i] if i < len(first) and first[i] else f"#{i + 1}" for i in range(width)]
    return CsvPreview(
        delimiter=delimiter,
        columns=columns,
        rows=rows[1:6],
        row_count=len(rows) - 1,
        guess=guess_mapping(delimiter, rows),
    )


class ForeignCurrency(ValueError):
    """An amount written in another currency than the household's."""

    def __init__(self, found: str, currency: str) -> None:
        super().__init__(
            f"The file's amounts are marked {found}, but the household uses {currency}. "
            "Kinbudget does not convert currencies."
        )


def parse_money(text: str, decimal: str, currency: str = DEFAULT_CURRENCY) -> int:
    """'1.234,56', '-12.30', '(5,00)', '12,00-', '€ 3,20' and "1'234.50" to cents. Never floats.

    A currency sign or code is allowed when it can stand for the household's currency.
    """
    cleaned = text.strip().replace("\u00a0", "").replace("\u202f", "").replace(" ", "")
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    cleaned = cleaned.strip("()")
    if cleaned.endswith("-"):
        negative, cleaned = True, cleaned[:-1]
    for sign in re.findall(r"[^\d.,+\-'’]+", cleaned):
        meant = currencies_written_as(sign)
        if not meant:
            raise ValueError(text)
        if currency not in meant:
            raise ForeignCurrency(sorted(meant)[0] if len(meant) == 1 else sign, currency)
        cleaned = cleaned.replace(sign, "", 1)
    thousands = "." if decimal == "," else ","
    if decimal == ".":
        cleaned = cleaned.replace("'", ",").replace("’", ",")  # Swiss grouping: 1'234.50
    # Digits, optionally in groups of three with the thousands mark, and at most two decimals.
    shape = rf"[+-]?(\d{{1,3}}({re.escape(thousands)}\d{{3}})+|\d+)({re.escape(decimal)}\d{{1,2}})?"
    if not re.fullmatch(shape, cleaned) and not re.fullmatch(
        rf"[+-]?{re.escape(decimal)}\d{{1,2}}", cleaned
    ):
        raise ValueError(text)
    cleaned = cleaned.replace(thousands, "").replace(decimal, ".")
    try:
        cents = int((Decimal(cleaned) * 100).to_integral_exact())
    except InvalidOperation as error:  # pragma: no cover
        raise ValueError(text) from error
    return -cents if negative else cents


@dataclass
class _Row:
    number: int
    booking: date
    value: date
    description: str
    amount: int
    balance: int | None


@dataclass
class _Problems:
    found: list[str] = field(default_factory=list)
    count: int = 0

    def add(self, message: str) -> None:
        self.count += 1
        if len(self.found) < 20:  # enough to find the fault, without a page of messages
            self.found.append(message)


def _cell(row: list[str], index: int | None) -> str:
    return row[index] if index is not None and index < len(row) else ""


def parse(
    content: bytes,
    mapping: CsvMapping,
    opening_cents: int | None,
    closing_cents: int | None,
    period: tuple[date, date] | None = None,
    number: str | None = None,
    currency: str = DEFAULT_CURRENCY,
) -> tuple[ParsedStatement, list[str]]:
    """Read the rows. Returns the statement and the problems found while reading it."""
    _, rows = read_rows(content, mapping.delimiter)
    if mapping.has_header:
        rows = rows[1:]
    if mapping.amounts == "amount" and mapping.amount is None:
        raise StatementError("Choose the amount column.")
    if mapping.amounts == "split" and (mapping.debit is None or mapping.credit is None):
        raise StatementError("Choose the money-out and money-in columns.")
    problems = _Problems()
    read: list[_Row] = []
    sign = -1 if mapping.negate else 1
    for number_, cells in enumerate(rows, start=2 if mapping.has_header else 1):
        try:
            booking = datetime.strptime(_cell(cells, mapping.date), mapping.date_format).date()  # noqa: DTZ007
            value = (
                datetime.strptime(_cell(cells, mapping.value_date), mapping.date_format).date()  # noqa: DTZ007
                if mapping.value_date is not None and _cell(cells, mapping.value_date)
                else booking
            )
            if mapping.amounts == "amount":
                amount = sign * parse_money(_cell(cells, mapping.amount), mapping.decimal, currency)
            else:
                out = _cell(cells, mapping.debit)
                into = _cell(cells, mapping.credit)
                amount = (parse_money(into, mapping.decimal, currency) if into else 0) - (
                    abs(parse_money(out, mapping.decimal, currency)) if out else 0
                )
            balance_text = _cell(cells, mapping.balance)
            balance = parse_money(balance_text, mapping.decimal, currency) if balance_text else None
        except ForeignCurrency as error:
            raise StatementError(str(error)) from error
        except ValueError:
            problems.add(f"Row {number_} of the file could not be read.")
            continue
        text = " ".join(" ".join(_cell(cells, i).split()) for i in mapping.description).strip()
        read.append(_Row(number_, booking, value, text or "(no description)", amount, balance))

    if not read and not problems.found:
        raise StatementError("The file has no rows.")
    if len(read) > 1 and read[0].booking > read[-1].booking:
        read.reverse()  # newest first in the file: statements run oldest first

    have_balances = mapping.balance is not None and all(r.balance is not None for r in read)
    opening = opening_cents
    if opening is None and have_balances and read:
        opening = (read[0].balance or 0) - read[0].amount
    closing = closing_cents
    if closing is None and have_balances and read:
        closing = read[-1].balance

    lines: list[ParsedLine] = []
    running = opening or 0
    for position, item in enumerate(read, start=1):
        running += item.amount
        lines.append(
            ParsedLine(
                page=1,
                row=position,
                booking_date=item.booking,
                value_date=item.value,
                description=item.description,
                amount_cents=item.amount,
                balance_cents=item.balance
                if have_balances and item.balance is not None
                else running,
            )
        )
    start, end = (
        period if period else ((read[0].booking, read[-1].booking) if read else (None, None))
    )
    statement = ParsedStatement(
        number=number,
        period_start=start,
        period_end=end,
        opening_cents=opening,
        closing_cents=closing,
        lines=lines,
        unreadable_rows=problems.count,
    )
    return statement, problems.found
