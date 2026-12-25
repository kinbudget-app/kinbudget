"""Banco Atlântico Europa statements. The layout is described in docs/statement-format.md."""

import io
import re
from datetime import date, datetime

import pdfplumber

from kinbudget_api.importers.base import (
    ParsedHold,
    ParsedLine,
    ParsedStatement,
    StatementError,
)

_DATE = r"\d{2}/\d{2}/\d{4}"
_MONEY = r"-?(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}"

_DATED = re.compile(rf"^{_DATE}\s+{_DATE}\b")
_LINE = re.compile(rf"^({_DATE})\s+({_DATE})\s+(.+?)\s+({_MONEY})\s+({_MONEY})$")
_HOLD = re.compile(rf"^({_DATE})\s+({_DATE})\s+(.+?)\s+({_MONEY})$")
_PERIOD = re.compile(rf"^(?:Period|Per[ií]odo)\b.*?({_DATE})\s*-\s*({_DATE})", re.I | re.M)
_NUMBER = re.compile(
    r"^(?:Statement number|N[uú]mero (?:do |de )?extrato|Extrato n[.º°o]*)\s+(\d+)", re.I | re.M
)
_OPENING = re.compile(rf"^(?:Opening balance|Saldo inicial)\s+({_MONEY})$", re.I)
_CLOSING = re.compile(rf"^(?:Closing balance|Saldo final)\s+({_MONEY})$", re.I)
_HOLDS_HEADING = re.compile(r"^(?:Captive movements|Movimentos cativos)\b", re.I)
_LINES_HEADING = re.compile(r"^(?:List of account transactions|Extrato de movimentos)\b", re.I)
# The bank sets words very close together. pdfplumber's default joins them ("Statementnumber"),
# so word gaps are measured relative to the font size.
_WORD_GAP = 0.15

_PAGE = re.compile(r"\bP[aá]g\.?\s*(\d+)\s*/\s*\d+", re.I)


def parse_money(text: str) -> int:
    return int(text.replace(".", "").replace(",", ""))


def parse_date(text: str) -> date:
    return datetime.strptime(text, "%d/%m/%Y").date()


class AtlanticoImporter:
    name = "atlantico"
    version = 1
    currency = "EUR"

    def parse(self, pdf: bytes) -> ParsedStatement:
        return parse_pages(_page_texts(pdf))


def _page_texts(pdf: bytes) -> list[str]:
    try:
        with pdfplumber.open(io.BytesIO(pdf)) as document:
            return [page.extract_text(x_tolerance_ratio=_WORD_GAP) or "" for page in document.pages]
    except Exception as error:  # pdfminer raises many unrelated types for damaged files
        raise StatementError("The file could not be opened as a PDF.") from error


def parse_pages(texts: list[str]) -> ParsedStatement:
    full = "\n".join(texts)
    if not full.strip():
        raise StatementError("This PDF has no text, so it is probably a scan. Use the bank's PDF.")
    if not any(_LINES_HEADING.match(line.strip()) for line in full.splitlines()):
        raise StatementError("This is not a Banco Atlântico Europa statement.")

    period = _PERIOD.search(full)
    number = _NUMBER.search(full)
    statement = ParsedStatement(
        number=number[1] if number else None,
        period_start=parse_date(period[1]) if period else None,
        period_end=parse_date(period[2]) if period else None,
        opening_cents=None,
        closing_cents=None,
    )

    # Holds come last and may run onto another page, which repeats the transactions heading.
    in_holds = False
    for page_number, text in _in_page_order(texts):
        row = 0
        for raw in text.splitlines():
            line = raw.strip()
            if _HOLDS_HEADING.match(line):
                in_holds = True
            elif opening := _OPENING.match(line):
                statement.opening_cents = parse_money(opening[1])
            elif closing := _CLOSING.match(line):
                statement.closing_cents = parse_money(closing[1])
            elif _DATED.match(line):
                row += 1
                _read_row(statement, line, page_number, row, in_holds)
    return statement


def _in_page_order(texts: list[str]) -> list[tuple[int, str]]:
    """Use the printed page numbers when all are present and distinct, else the file order."""
    printed = [int(match[1]) if (match := _PAGE.search(text)) else None for text in texts]
    numbers = [number for number in printed if number is not None]
    if len(numbers) == len(texts) and len(set(numbers)) == len(numbers):
        return sorted(zip(numbers, texts, strict=True))
    return list(enumerate(texts, start=1))


def _read_row(statement: ParsedStatement, line: str, page: int, row: int, in_holds: bool) -> None:
    match = (_HOLD if in_holds else _LINE).match(line)
    if not match or (in_holds and _LINE.match(line)):
        statement.unreadable_rows += 1
        return
    try:
        booked, valued = parse_date(match[1]), parse_date(match[2])
    except ValueError:
        statement.unreadable_rows += 1
        return
    description = " ".join(match[3].split())
    if in_holds:
        statement.holds.append(ParsedHold(booked, valued, description, parse_money(match[4])))
    else:
        statement.lines.append(
            ParsedLine(
                page, row, booked, valued, description, parse_money(match[4]), parse_money(match[5])
            )
        )
