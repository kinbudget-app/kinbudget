import pytest

from kinbudget_api.importers.atlantico import AtlanticoImporter, parse_money
from kinbudget_api.importers.base import StatementError, reconcile
from tests.pdfs import march

importer = AtlanticoImporter()


def test_reads_a_statement_and_reconciles() -> None:
    fake = march()
    parsed = importer.parse(fake.pdf())
    assert reconcile(parsed) == []
    assert parsed.number == "7"
    assert [line.amount_cents for line in parsed.lines] == [row[2] for row in fake.rows]
    assert parsed.closing_cents == fake.closing


def test_holds_are_kept_apart() -> None:
    parsed = importer.parse(march().pdf())
    assert [hold.amount_cents for hold in parsed.holds] == [94_336]
    assert all("Cativo" not in line.description for line in parsed.lines)


def test_holds_that_continue_on_another_page() -> None:
    holds = [("30/03/2026", "Cativo a Débito", cents) for cents in (100, 200, 300)]
    parsed = importer.parse(march(holds=holds, holds_split_at=1).pdf())
    assert reconcile(parsed) == []
    assert [hold.amount_cents for hold in parsed.holds] == [100, 200, 300]
    assert len(parsed.lines) == 9


def test_page_breaks_mixed_headings_and_shuffled_pages() -> None:
    fake = march(per_page=3, page_order=[0, 3, 2, 1])
    parsed = importer.parse(fake.pdf())
    assert reconcile(parsed) == []
    assert len(parsed.lines) == 9


def test_wrong_balance_is_reported() -> None:
    problems = reconcile(importer.parse(march(wrong_balance_at=4).pdf()))
    assert any("row 5" in problem for problem in problems)


def test_lost_minus_sign_is_reported() -> None:
    parsed = importer.parse(march().pdf())
    first = parsed.lines[1]
    parsed.lines[1] = type(first)(**{**first.__dict__, "amount_cents": -first.amount_cents})
    assert reconcile(parsed)


def test_other_files_are_rejected() -> None:
    with pytest.raises(StatementError):
        importer.parse(b"not a pdf")


@pytest.mark.parametrize(
    ("text", "cents"), [("5.657,80", 565_780), ("-0,07", -7), ("1.234.567,89", 123_456_789)]
)
def test_money(text: str, cents: int) -> None:
    assert parse_money(text) == cents
