"""CSV statements (mapped by the user, checked against typed balances) and the CSV export."""

import csv
import io
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kinbudget_api.importers import csv_file
from tests.helpers import listing, manual

BANK = (
    "Date;Value date;Description;Debit;Credit;Balance\n"
    "02/04/2026;02/04/2026;SHOP ONE;12,50;;987,50\n"
    "05/04/2026;05/04/2026;PAY EMPLOYER;;1.500,00;2.487,50\n"
    "09/04/2026;09/04/2026;SHOP TWO;100,00;;2.387,50\n"
)
SINGLE = (
    "Date,Details,Amount\n"
    "2026-04-02,Shop one,-12.50\n2026-04-05,Pay,1500.00\n2026-04-09,Shop two,-100.00\n"
)


def account_id(api: TestClient) -> int:
    return next(a["id"] for a in api.get("/api/accounts").json() if a["type"] == "bank")


def preview(api: TestClient, text: str | bytes, **params: Any) -> dict[str, Any]:
    data = text.encode() if isinstance(text, str) else text
    answer = api.post(
        "/api/statements/csv/preview", params=params, files={"file": ("s.csv", data, "text/csv")}
    )
    assert answer.status_code == 200, answer.text
    return answer.json()  # type: ignore[no-any-return]


def send(
    api: TestClient,
    text: str | bytes,
    mapping: dict[str, Any],
    status: int = 201,
    **fields: Any,
) -> dict[str, Any]:
    data = text.encode() if isinstance(text, str) else text
    form = {
        "account_id": str(fields.pop("account_id", account_id(api))),
        "mapping": json.dumps(mapping),
    }
    form |= {key: str(value) for key, value in fields.items() if value is not None}
    answer = api.post("/api/statements/csv", data=form, files={"file": ("s.csv", data, "text/csv")})
    assert answer.status_code == status, answer.text
    return answer.json()  # type: ignore[no-any-return]


SPLIT = {
    "delimiter": ";", "date": 0, "value_date": 1, "description": [2], "amounts": "split",
    "debit": 3, "credit": 4, "balance": 5, "date_format": "%d/%m/%Y", "decimal": ",",
}  # fmt: skip
ONE = {
    "delimiter": ",",
    "date": 0,
    "description": [1],
    "amount": 2,
    "date_format": "%Y-%m-%d",
    "decimal": ".",
}


# --- reading money ---


@pytest.mark.parametrize(
    ("text", "decimal", "cents"),
    [
        ("12,50", ",", 1250),
        ("1.234,56", ",", 123456),
        ("-1.234,56", ",", -123456),
        ("1,234.56", ".", 123456),
        ("-0.05", ".", -5),
        ("(5,00)", ",", -500),
        ("12,00-", ",", -1200),
        ("€ 3,20", ",", 320),
        ("3", ",", 300),
        ("+7.5", ".", 750),
        ("1\u00a0000,00", ",", 100000),
    ],
)
def test_money_is_read_to_the_cent(text: str, decimal: str, cents: int) -> None:
    assert csv_file.parse_money(text, decimal) == cents


@pytest.mark.parametrize(
    "text", ["", "abc", "1,234", "1.2.3", "12,345", "--5", "1e5", "1.23", "12.3456", "1,5,5"]
)
def test_unclear_money_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        csv_file.parse_money(text, ",")


# --- preview ---


def test_preview_guesses_a_bank_with_split_columns(api: TestClient) -> None:
    got = preview(api, BANK)
    assert got["delimiter"] == ";" and got["row_count"] == 3
    assert got["columns"] == ["Date", "Value date", "Description", "Debit", "Credit", "Balance"]
    guess = got["guess"]
    assert (guess["date"], guess["value_date"], guess["description"]) == (0, 1, [2])
    assert (guess["amounts"], guess["debit"], guess["credit"], guess["balance"]) == (
        "split",
        3,
        4,
        5,
    )
    assert (guess["date_format"], guess["decimal"]) == ("%d/%m/%Y", ",")


def test_preview_guesses_a_single_amount_column(api: TestClient) -> None:
    guess = preview(api, SINGLE)["guess"]
    assert (guess["delimiter"], guess["date_format"], guess["decimal"]) == (",", "%Y-%m-%d", ".")
    assert (guess["amounts"], guess["amount"], guess["description"]) == ("amount", 2, [1])


def test_preview_without_a_guess_still_shows_the_columns(api: TestClient) -> None:
    got = preview(api, "a,b\nx,y\n")
    assert got["guess"] is None and got["columns"] == ["a", "b"]


def test_preview_reads_accents_in_other_encodings(api: TestClient) -> None:
    text = "Date;Description;Amount\n02/04/2026;Café São João;-3,00\n"
    assert preview(api, text.encode("cp1252"))["rows"][0][1] == "Café São João"
    assert preview(api, b"\xef\xbb\xbf" + text.encode())["columns"][0] == "Date"


@pytest.mark.parametrize("data", [b"", b"\n\n", b"a\x00b,c\n1,2\n"])
def test_preview_refuses_files_that_are_not_csv(api: TestClient, data: bytes) -> None:
    answer = api.post("/api/statements/csv/preview", files={"file": ("s.csv", data, "text/csv")})
    assert answer.status_code == 422


# --- import ---


def test_a_csv_with_a_balance_column_reconciles_by_itself(api: TestClient) -> None:
    draft = send(api, BANK, SPLIT)
    assert draft["problems"] == [] and draft["line_count"] == 3
    assert (draft["opening_cents"], draft["closing_cents"]) == (100_000, 238_750)
    assert (draft["period_start"], draft["period_end"]) == ("2026-04-02", "2026-04-09")
    assert [(r["description"], r["amount_cents"]) for r in draft["lines"]] == [
        ("SHOP ONE", -1250), ("PAY EMPLOYER", 150_000), ("SHOP TWO", -10_000)
    ]  # fmt: skip
    assert api.post(f"/api/statements/{draft['id']}/commit").status_code == 200
    assert listing(api, account="bank")["total"] == 3


def test_a_csv_without_balances_is_checked_against_the_typed_ones(api: TestClient) -> None:
    ok = send(
        api, SINGLE, ONE, opening_cents=50_000, closing_cents=50_000 - 1250 + 150_000 - 10_000
    )
    assert ok["problems"] == []
    assert [r["balance_cents"] for r in ok["lines"]] == [48_750, 198_750, 188_750]


def test_a_wrong_closing_balance_blocks_the_commit(api: TestClient) -> None:
    draft = send(api, SINGLE, ONE, opening_cents=50_000, closing_cents=1)
    assert "closing balance" in " ".join(draft["problems"])
    assert api.post(f"/api/statements/{draft['id']}/commit").status_code == 409
    assert listing(api)["total"] == 0


def test_balances_are_needed_when_the_file_has_none(api: TestClient) -> None:
    draft = send(api, SINGLE, ONE)
    assert "Opening balance not found." in draft["problems"]
    assert "Closing balance not found." in draft["problems"]
    assert api.post(f"/api/statements/{draft['id']}/commit").status_code == 409


def test_a_balance_column_that_disagrees_with_the_rows_is_caught(api: TestClient) -> None:
    broken = BANK.replace("2.487,50", "2.487,51")
    draft = send(api, broken, SPLIT)
    assert any("does not add up" in p for p in draft["problems"])
    assert api.post(f"/api/statements/{draft['id']}/commit").status_code == 409


def test_newest_first_files_are_put_in_order(api: TestClient) -> None:
    text = (
        "Date,Details,Amount\n"
        "2026-04-09,Shop two,-100.00\n2026-04-05,Pay,1500.00\n2026-04-02,Shop one,-12.50\n"
    )
    draft = send(api, text, ONE, opening_cents=0, closing_cents=138_750)
    assert [r["description"] for r in draft["lines"]] == ["Shop one", "Pay", "Shop two"]
    assert draft["problems"] == []


def test_card_exports_with_positive_spending_can_be_flipped(api: TestClient) -> None:
    text = "Date,Details,Amount\n2026-04-02,Shop one,12.50\n2026-04-03,Refund,-2.50\n"
    draft = send(api, text, ONE | {"negate": True}, opening_cents=0, closing_cents=-1000)
    assert [r["amount_cents"] for r in draft["lines"]] == [-1250, 250] and draft["problems"] == []


def test_rows_that_cannot_be_read_are_reported_and_block(api: TestClient) -> None:
    text = SINGLE + "not a date,Bad,1.00\n2026-04-10,Bad money,abc\n"
    draft = send(api, text, ONE, opening_cents=50_000, closing_cents=188_750)
    assert "2 row(s) could not be read." in draft["problems"]
    assert "Row 5 of the file could not be read." in draft["problems"]
    assert api.post(f"/api/statements/{draft['id']}/commit").status_code == 409


def test_descriptions_can_join_several_columns(api: TestClient) -> None:
    text = "Date,Payee,Memo,Amount\n2026-04-02,Shop,card  1234,-1.00\n"
    mapping = ONE | {"description": [1, 2], "amount": 3}
    draft = send(api, text, mapping, opening_cents=0, closing_cents=-100)
    assert draft["lines"][0]["description"] == "Shop card 1234"


def test_a_period_can_be_given(api: TestClient) -> None:
    draft = send(
        api, SINGLE, ONE, opening_cents=0, closing_cents=138_750,
        period_start="2026-04-01", period_end="2026-04-30",
    )  # fmt: skip
    assert (draft["period_start"], draft["period_end"]) == ("2026-04-01", "2026-04-30")
    assert send(api, SINGLE + "\n", ONE, 422, period_start="2026-04-01") is not None


def test_a_period_must_cover_the_rows(api: TestClient) -> None:
    draft = send(
        api, SINGLE, ONE, opening_cents=0, closing_cents=138_750,
        period_start="2026-04-03", period_end="2026-04-30",
    )  # fmt: skip
    assert any("outside the period" in p for p in draft["problems"])


def test_the_same_file_is_not_added_twice(api: TestClient) -> None:
    send(api, SINGLE, ONE, opening_cents=0, closing_cents=138_750)
    again = send(api, SINGLE, ONE, 409, opening_cents=0, closing_cents=138_750)
    assert "already" in again["detail"]


def test_overlapping_csv_months_cannot_both_be_committed(api: TestClient) -> None:
    first = send(api, SINGLE, ONE, opening_cents=0, closing_cents=138_750)
    api.post(f"/api/statements/{first['id']}/commit")
    other = SINGLE.replace("Shop one", "Shop uno")
    second = send(api, other, ONE, opening_cents=0, closing_cents=138_750)
    assert api.post(f"/api/statements/{second['id']}/commit").status_code == 409


def test_bad_requests_are_refused(api: TestClient) -> None:
    assert send(api, SINGLE, {"nonsense": 1}, 422)["detail"]
    assert send(api, SINGLE, ONE | {"amount": None}, 422)["detail"] == "Choose the amount column."
    assert send(api, SINGLE, ONE | {"date_format": "%Y"}, 201)["problems"]  # unreadable dates
    cash = next(a["id"] for a in api.get("/api/accounts").json() if a["type"] == "cash")
    assert send(api, SINGLE, ONE, 422, account_id=cash)["detail"]
    assert send(api, SINGLE, ONE, 404, account_id=999)["detail"]
    reversed_ = {"period_start": "2026-05-01", "period_end": "2026-04-01"}
    assert send(api, SINGLE, ONE, 422, **reversed_)["detail"]
    assert send(api, SINGLE, ONE | {"delimiter": "x"}, 422)["detail"]
    assert send(api, SINGLE, ONE | {"date": 999}, 422)["detail"]


def test_the_original_file_can_be_downloaded(api: TestClient) -> None:
    draft = send(api, SINGLE, ONE, opening_cents=0, closing_cents=138_750)
    got = api.get(f"/api/statements/{draft['id']}/file")
    assert got.content == SINGLE.encode()
    assert got.headers["content-type"].startswith("text/csv")
    assert got.headers["content-disposition"].startswith("attachment")


def test_the_mapping_is_remembered_for_the_account(api: TestClient) -> None:
    send(api, BANK, SPLIT)
    other = BANK.replace("SHOP ONE", "SHOP UNO")
    got = preview(api, other, account_id=account_id(api))["guess"]
    assert got["amounts"] == "split" and got["debit"] == 3
    saved = SPLIT | {"balance": None, "description": [2, 1]}
    send(api, other, saved, opening_cents=100_000, closing_cents=238_750)
    again = preview(api, other.replace("SHOP TWO", "X"), account_id=account_id(api))["guess"]
    assert again["description"] == [2, 1]
    nothing = preview(api, SINGLE, account_id=account_id(api))["guess"]  # does not fit: guessed
    assert nothing["amount"] == 2


def test_csv_works_for_a_second_bank_account(api: TestClient) -> None:
    second = api.post("/api/accounts", json={"name": "Other bank"}).json()["id"]
    draft = send(api, BANK, SPLIT, account_id=second)
    api.post(f"/api/statements/{draft['id']}/commit")
    assert listing(api, account_id=second)["total"] == 3
    assert (
        next(a for a in api.get("/api/accounts").json() if a["id"] == second)["balance_cents"]
        == 238_750
    )


# --- export ---


def rows_of(api: TestClient, **params: Any) -> list[dict[str, str]]:
    got = api.get("/api/export/transactions.csv", params=params)
    assert got.status_code == 200
    assert got.headers["content-type"].startswith("text/csv")
    assert got.headers["content-disposition"].startswith("attachment")
    assert got.text.startswith("\ufeff")
    return list(csv.DictReader(io.StringIO(got.text.lstrip("\ufeff"))))


def test_export_lists_transactions_with_plain_amounts(api: TestClient) -> None:
    manual(
        api, description="Feira, fruta", amount_cents=-1_234, date="2026-03-06", notes="line\nbreak"
    )
    manual(api, description="Gift", kind="income", amount_cents=500, date="2026-03-07")
    rows = rows_of(api)
    assert [r["date"] for r in rows] == ["2026-03-06", "2026-03-07"]
    assert rows[0]["amount"] == "-12.34" and rows[0]["description"] == "Feira, fruta"
    assert rows[0]["notes"] == "line break" and rows[0]["account"] == "Cash"
    assert (rows[1]["amount"], rows[1]["kind"], rows[1]["payment_method"]) == (
        "5.00",
        "income",
        "cash",
    )


def test_export_follows_the_filters(api: TestClient) -> None:
    manual(api, description="Alpha", date="2026-03-06")
    manual(api, description="Beta", date="2026-04-06", kind="expense")
    assert [r["description"] for r in rows_of(api, start="2026-04-01")] == ["Beta"]
    assert [r["description"] for r in rows_of(api, q="alp")] == ["Alpha"]
    assert rows_of(api, account="bank") == []


def test_export_with_nothing_is_just_the_header(api: TestClient) -> None:
    got = api.get("/api/export/transactions.csv").text.lstrip("\ufeff").strip().split("\r\n")
    assert len(got) == 1 and got[0].startswith("date,account,description,amount")


@pytest.mark.parametrize("text", ["=1+1", "+cmd", "-2+3", "@SUM(A1)", "\t=x"])
def test_export_neutralises_spreadsheet_formulas(api: TestClient, text: str) -> None:
    manual(api, description=text, notes=text)
    row = rows_of(api)[0]
    # The app trims a description before saving it, but not a note.
    assert row["description"] == "'" + text.strip() and row["notes"] == "'" + text
    assert row["amount"] == "-30.00"  # numbers are left alone


def test_export_includes_category_and_merchant(api: TestClient) -> None:
    from tests.helpers import category

    manual(api, description="Shop", merchant="Corner shop", category_id=category(api, "Groceries"))
    row = rows_of(api)[0]
    assert row["merchant"] == "Corner shop" and row["category"].endswith("Groceries")


def test_export_needs_a_login(anonymous: TestClient) -> None:
    assert anonymous.get("/api/export/transactions.csv").status_code == 401
    assert (
        anonymous.post("/api/statements/csv/preview", files={"file": ("a.csv", b"a")}).status_code
        == 401
    )
