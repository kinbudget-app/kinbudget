"""Several bank accounts, each with its own statements and balance."""

from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import listing, manual
from tests.pdfs import FakeStatement, march


def new_account(api: TestClient, name: str = "Savings", status: int = 201) -> dict[str, Any]:
    answer = api.post("/api/accounts", json={"name": name})
    assert answer.status_code == status, answer.text
    return answer.json()


def add_to(api: TestClient, fake: FakeStatement, account_id: int) -> dict[str, Any]:
    answer = api.post(
        "/api/statements",
        params={"account_id": account_id},
        files={"file": ("m.pdf", fake.pdf(), "application/pdf")},
    )
    assert answer.status_code == 201, answer.text
    done = api.post(f"/api/statements/{answer.json()['id']}/commit")
    assert done.status_code == 200, done.text
    return done.json()


def balance_of(api: TestClient, account_id: int) -> int | None:
    accounts = {a["id"]: a for a in api.get("/api/accounts").json()}
    return accounts[account_id]["balance_cents"]  # type: ignore[no-any-return]


def main_bank(api: TestClient) -> int:
    return next(a["id"] for a in api.get("/api/accounts").json() if a["type"] == "bank")


def test_add_and_rename_a_bank_account(api: TestClient) -> None:
    item = new_account(api, "  Savings   pot ")
    assert (item["type"], item["name"], item["balance_cents"]) == ("bank", "Savings pot", None)
    renamed = api.put(f"/api/accounts/{item['id']}", json={"name": "Holiday"}).json()
    assert renamed["name"] == "Holiday"
    assert len(api.get("/api/accounts").json()) == 3


def test_names_are_unique_ignoring_case(api: TestClient) -> None:
    new_account(api, "Savings")
    new_account(api, "savings", status=409)
    other = new_account(api, "Other")
    assert api.put(f"/api/accounts/{other['id']}", json={"name": "SAVINGS"}).status_code == 409
    assert api.put(f"/api/accounts/{other['id']}", json={"name": "Other"}).status_code == 200


def test_there_is_still_only_one_cash_account(api: TestClient) -> None:
    cash = next(a for a in api.get("/api/accounts").json() if a["type"] == "cash")
    assert api.delete(f"/api/accounts/{cash['id']}").status_code == 409


def test_a_statement_goes_to_the_account_it_was_uploaded_to(api: TestClient) -> None:
    first, second = main_bank(api), new_account(api)["id"]
    add_to(api, march(), second)
    assert balance_of(api, second) == march().closing
    assert balance_of(api, first) is None
    assert listing(api, account_id=second)["total"] == 9
    assert listing(api, account_id=first)["total"] == 0
    assert listing(api, account="bank")["total"] == 9
    statements = api.get("/api/statements").json()["items"]
    assert [s["account_id"] for s in statements] == [second]


def test_without_an_account_it_goes_to_the_main_bank_account(api: TestClient) -> None:
    first = main_bank(api)
    new_account(api)
    answer = api.post(
        "/api/statements", files={"file": ("m.pdf", march().pdf(), "application/pdf")}
    )
    assert answer.json()["account_id"] == first


def test_the_same_month_can_be_added_to_two_accounts(api: TestClient) -> None:
    first, second = main_bank(api), new_account(api)["id"]
    other = march(rows=[("05/03/2026", "LOJA VERDE", -1_500)], opening=10_000)
    add_to(api, march(), first)
    add_to(api, other, second)  # same statement number and period, another account
    assert balance_of(api, first) == march().closing
    assert balance_of(api, second) == other.closing


def test_overlap_is_only_checked_within_an_account(api: TestClient) -> None:
    first, second = main_bank(api), new_account(api)["id"]
    add_to(api, march(), first)
    draft = api.post(
        "/api/statements",
        params={"account_id": second},
        files={"file": ("x.pdf", march(number=99).pdf(), "application/pdf")},
    ).json()
    assert api.post(f"/api/statements/{draft['id']}/commit").status_code == 200
    again = api.post(
        "/api/statements",
        params={"account_id": first},
        files={"file": ("y.pdf", march(number=100).pdf(), "application/pdf")},
    ).json()
    assert api.post(f"/api/statements/{again['id']}/commit").status_code == 409


def test_a_statement_cannot_go_to_cash_or_to_nowhere(api: TestClient) -> None:
    cash = next(a["id"] for a in api.get("/api/accounts").json() if a["type"] == "cash")
    files = {"file": ("m.pdf", march().pdf(), "application/pdf")}
    assert api.post("/api/statements", params={"account_id": cash}, files=files).status_code == 422
    assert api.post("/api/statements", params={"account_id": 999}, files=files).status_code == 404


def test_missing_months_name_the_account(api: TestClient) -> None:
    first, second = main_bank(api), new_account(api)["id"]
    add_to(api, march(), first)
    add_to(
        api,
        march(number=9, period=("01/05/2026", "31/05/2026"), opening=march().closing, rows=[]),
        first,
    )
    add_to(api, march(), second)
    gaps = api.get("/api/statements").json()["missing"]
    assert [g["account_id"] for g in gaps] == [first]


def test_manual_entries_can_go_to_a_chosen_bank_account(api: TestClient) -> None:
    second = new_account(api)["id"]
    item = manual(api, account="bank", account_id=second, description="Deposit", amount_cents=500)
    assert item["account_id"] == second
    assert manual(api, account="bank", description="Deposit 2")["account_id"] == main_bank(api)
    cash = next(a["id"] for a in api.get("/api/accounts").json() if a["type"] == "cash")
    manual(api, account="bank", account_id=cash, status=422)  # not a bank account


def test_atm_withdrawal_from_any_bank_account_has_a_cash_mirror(api: TestClient) -> None:
    second = new_account(api)["id"]
    item = manual(
        api,
        account="bank",
        account_id=second,
        kind="transfer",
        payment_method="atm",
        amount_cents=-2_000,
        description="Withdrawal",
    )
    rows = listing(api, q="Withdrawal")["items"]
    assert sorted((r["account"], r["amount_cents"]) for r in rows) == [
        ("bank", -2_000),
        ("cash", 2_000),
    ]
    assert item["account_id"] == second


def test_an_unused_account_can_be_deleted_but_not_the_last_bank(api: TestClient) -> None:
    second = new_account(api)["id"]
    assert api.delete(f"/api/accounts/{second}").status_code == 204
    assert api.delete(f"/api/accounts/{main_bank(api)}").status_code == 409


def test_an_account_with_entries_is_kept(api: TestClient) -> None:
    second = new_account(api)["id"]
    manual(api, account="bank", account_id=second)
    assert api.delete(f"/api/accounts/{second}").status_code == 409
    third = new_account(api, "Third")["id"]
    add_to(api, march(), third)
    assert api.delete(f"/api/accounts/{third}").status_code == 409
