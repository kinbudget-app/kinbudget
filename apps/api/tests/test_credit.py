"""Credit cards: charges count as spending, payments to the card never do."""

import json
from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import listing, manual
from tests.test_csv import ONE

CARD_CSV = (
    "Date,Details,Amount\n"
    "2026-04-02,Shop one,50.00\n"
    "2026-04-05,PAYMENT RECEIVED,-30.00\n"
    "2026-04-09,Refund shop,-5.00\n"
)  # spending is positive, as on many card exports


def new_card(api: TestClient, name: str = "Visa") -> int:
    answer = api.post("/api/accounts", json={"name": name, "type": "credit"})
    assert answer.status_code == 201, answer.text
    assert answer.json()["type"] == "credit"
    return answer.json()["id"]  # type: ignore[no-any-return]


def import_card(api: TestClient, card: int, closing: int = -1_500) -> dict[str, Any]:
    mapping = ONE | {"negate": True}
    answer = api.post(
        "/api/statements/csv",
        data={
            "account_id": str(card),
            "mapping": json.dumps(mapping),
            "opening_cents": "0",
            "closing_cents": str(closing),
        },
        files={"file": ("card.csv", CARD_CSV.encode(), "text/csv")},
    )
    assert answer.status_code == 201, answer.text
    return answer.json()  # type: ignore[no-any-return]


def commit(api: TestClient, draft: dict[str, Any]) -> None:
    assert draft["problems"] == [], draft["problems"]
    assert api.post(f"/api/statements/{draft['id']}/commit").status_code == 200


def test_a_card_is_a_new_account_type(api: TestClient) -> None:
    card = new_card(api)
    kinds = sorted(a["type"] for a in api.get("/api/accounts").json())
    assert kinds == ["bank", "cash", "credit"]
    assert api.put(f"/api/accounts/{card}", json={"name": "Gold"}).json()["type"] == "credit"
    assert api.post("/api/accounts", json={"name": "x", "type": "cash"}).status_code == 422


def test_money_in_on_a_card_is_never_income(api: TestClient) -> None:
    card = new_card(api)
    commit(api, import_card(api, card))
    rows = {r["description"]: r for r in listing(api, account="credit")["items"]}
    assert rows["Shop one"]["amount_cents"] == -5_000 and rows["Shop one"]["kind"] == "expense"
    assert rows["PAYMENT RECEIVED"]["amount_cents"] == 3_000
    assert rows["Refund shop"]["amount_cents"] == 500 and rows["Refund shop"]["kind"] == "expense"
    assert all(r["kind"] != "income" for r in rows.values())
    assert listing(api)["income_cents"] == 0


def test_a_payment_marked_as_a_transfer_is_not_spending(api: TestClient) -> None:
    card = new_card(api)
    commit(api, import_card(api, card))
    payment = next(r for r in listing(api, q="PAYMENT")["items"])
    assert (
        api.patch(f"/api/transactions/{payment['id']}", json={"kind": "transfer"}).status_code
        == 200
    )
    got = listing(api)
    assert got["spending_cents"] == 5_000 - 500  # the charge, less the refund
    assert got["income_cents"] == 0


def test_a_rule_can_mark_card_payments_as_transfers(api: TestClient) -> None:
    api.post("/api/rules", json={"pattern": "PAYMENT RECEIVED", "kind": "transfer"})
    card = new_card(api)
    commit(api, import_card(api, card))
    assert listing(api, kind="transfer")["total"] == 1
    assert listing(api)["spending_cents"] == 4_500


def test_the_card_balance_is_what_is_owed(api: TestClient) -> None:
    card = new_card(api)
    assert (
        next(a for a in api.get("/api/accounts").json() if a["id"] == card)["balance_cents"] is None
    )
    commit(api, import_card(api, card))
    account = next(a for a in api.get("/api/accounts").json() if a["id"] == card)
    assert account["balance_cents"] == -1_500


def test_a_card_statement_is_checked_like_any_other(api: TestClient) -> None:
    card = new_card(api)
    draft = import_card(api, card, closing=1)
    assert draft["problems"]
    assert api.post(f"/api/statements/{draft['id']}/commit").status_code == 409


def test_cards_and_banks_keep_separate_statement_histories(api: TestClient) -> None:
    card = new_card(api)
    commit(api, import_card(api, card))
    bank = next(a["id"] for a in api.get("/api/accounts").json() if a["type"] == "bank")
    assert [g for g in api.get("/api/statements").json()["missing"]] == []
    other = api.post(
        "/api/statements",
        params={"account_id": bank},
        files={"file": ("m.pdf", b"%PDF-not a statement", "application/pdf")},
    )
    assert other.status_code == 422


def test_manual_entries_can_go_on_a_card(api: TestClient) -> None:
    card = new_card(api)
    item = manual(
        api, account="credit", account_id=card, amount_cents=-2_500, description="Online shop"
    )
    assert item["account"] == "credit" and item["account_id"] == card and item["kind"] == "expense"
    refund = manual(api, account="credit", account_id=card, amount_cents=900, kind="expense")
    assert refund["amount_cents"] == 900
    assert listing(api)["spending_cents"] == 1_600
    manual(api, account="credit", account_id=999, status=404)
    bank = next(a["id"] for a in api.get("/api/accounts").json() if a["type"] == "bank")
    manual(api, account="credit", account_id=bank, status=422)


def test_a_card_withdrawal_has_no_cash_side(api: TestClient) -> None:
    card = new_card(api)
    manual(
        api,
        account="credit",
        account_id=card,
        kind="transfer",
        payment_method="atm",
        amount_cents=-1_000,
    )
    assert listing(api, account="cash")["total"] == 0


def test_an_unused_card_can_be_deleted_and_a_used_one_is_kept(api: TestClient) -> None:
    first, second = new_card(api, "A"), new_card(api, "B")
    assert api.delete(f"/api/accounts/{first}").status_code == 204
    manual(api, account="credit", account_id=second)
    assert api.delete(f"/api/accounts/{second}").status_code == 409


def test_a_card_is_not_part_of_the_bank_balance_or_gaps(api: TestClient) -> None:
    card = new_card(api)
    commit(api, import_card(api, card))
    banks = [a for a in api.get("/api/accounts").json() if a["type"] == "bank"]
    assert [a["balance_cents"] for a in banks] == [None]
