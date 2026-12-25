"""A payment to a credit card is on both statements, and counts as spending on neither."""

import json
from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import listing
from tests.test_csv import ONE


def new_card(api: TestClient, name: str = "Visa") -> int:
    return api.post("/api/accounts", json={"name": name, "type": "credit"}).json()["id"]  # type: ignore[no-any-return]


def bank_id(api: TestClient) -> int:
    return next(a["id"] for a in api.get("/api/accounts").json() if a["type"] == "bank")


def statement(
    api: TestClient, account: int, rows: list[tuple[str, str, str]], negate: bool = False
) -> dict[str, Any]:
    """Rows are (date, description, amount). The closing balance is made to fit."""
    text = "Date,Details,Amount\n" + "".join(f"{d},{t},{a}\n" for d, t, a in rows)
    total = sum(round(float(a) * 100) for _, _, a in rows) * (-1 if negate else 1)
    answer = api.post(
        "/api/statements/csv",
        data={
            "account_id": str(account),
            "mapping": json.dumps(ONE | {"negate": negate}),
            "opening_cents": "0",
            "closing_cents": str(total),
        },
        files={"file": ("s.csv", text.encode(), "text/csv")},
    )
    assert answer.status_code == 201, answer.text
    assert answer.json()["problems"] == [], answer.json()["problems"]
    return answer.json()  # type: ignore[no-any-return]


def commit(api: TestClient, draft: dict[str, Any]) -> None:
    assert api.post(f"/api/statements/{draft['id']}/commit").status_code == 200


def row(api: TestClient, q: str) -> dict[str, Any]:
    items = listing(api, q=q)["items"]
    assert len(items) == 1, items
    return items[0]  # type: ignore[no-any-return]


def month(
    api: TestClient, card: int, bank_text: str = "Card payment", card_text: str = "Payment thanks"
) -> int:
    """A bank month and a card month with one payment of 300.00 on 2026-04-10 and 2026-04-11."""
    bank = statement(
        api,
        bank_id(api),
        [("2026-04-02", "Grocer", "-40.00"), ("2026-04-10", bank_text, "-300.00")],
    )
    cardm = statement(
        api,
        card,
        [("2026-04-03", "Shop online", "80.00"), ("2026-04-11", card_text, "-300.00")],
        negate=True,
    )
    commit(api, bank)
    commit(api, cardm)
    return card


def test_a_payment_is_paired_when_the_texts_say_so(api: TestClient) -> None:
    month(api, new_card(api))
    pay, got = row(api, "Card payment"), row(api, "Payment thanks")
    assert pay["kind"] == got["kind"] == "transfer"
    assert pay["card_payment"] and got["card_payment"]
    assert pay["status"] == got["status"] == "auto"
    assert listing(api)["spending_cents"] == 4_000 + 8_000  # the grocer and the card charge only
    assert listing(api)["income_cents"] == 0


def test_without_a_hint_it_is_only_suggested(api: TestClient) -> None:
    month(api, new_card(api), bank_text="Transfer 123", card_text="Received")
    assert not row(api, "Transfer 123")["card_payment"]
    assert listing(api)["spending_cents"] == 4_000 + 30_000 + 8_000 - 30_000  # card row is a refund
    [suggestion] = api.get("/api/card-payments").json()
    assert suggestion["payment"]["description"] == "Transfer 123"
    assert [c["description"] for c in suggestion["candidates"]] == ["Received"]


def test_the_user_can_pair_a_suggestion(api: TestClient) -> None:
    month(api, new_card(api), bank_text="Transfer 123", card_text="Received")
    [suggestion] = api.get("/api/card-payments").json()
    answer = api.post(
        "/api/card-payments",
        json={"bank_id": suggestion["payment"]["id"], "card_id": suggestion["candidates"][0]["id"]},
    )
    assert answer.status_code == 201 and answer.json()["card_payment"]
    assert (
        row(api, "Received")["kind"] == "transfer" and row(api, "Received")["status"] == "confirmed"
    )
    assert listing(api)["spending_cents"] == 12_000
    assert api.get("/api/card-payments").json() == []


def test_calling_one_side_a_transfer_is_enough_to_pair(api: TestClient) -> None:
    month(api, new_card(api), bank_text="Transfer 123", card_text="Received")
    pay = row(api, "Transfer 123")
    assert api.patch(f"/api/transactions/{pay['id']}", json={"kind": "transfer"}).status_code == 200
    assert row(api, "Received")["card_payment"] and row(api, "Transfer 123")["card_payment"]
    assert listing(api)["spending_cents"] == 12_000


def test_an_unclear_match_is_never_paired_automatically(api: TestClient) -> None:
    card = new_card(api)
    bank = statement(
        api,
        bank_id(api),
        [("2026-04-09", "Card payment", "-300.00"), ("2026-04-10", "Card payment two", "-300.00")],
    )
    commit(api, bank)
    commit(api, statement(api, card, [("2026-04-11", "Payment thanks", "-300.00")], negate=True))
    assert (
        not row(api, "Card payment two")["card_payment"]
        and not row(api, "Payment thanks")["card_payment"]
    )
    assert (
        len(api.get("/api/card-payments").json()) == 2
    )  # both are offered, for the user to choose


def test_different_amounts_or_far_apart_dates_do_not_match(api: TestClient) -> None:
    card = new_card(api)
    commit(api, statement(api, bank_id(api), [("2026-04-01", "Card payment", "-300.00")]))
    commit(api, statement(api, card, [("2026-04-09", "Payment thanks", "-300.00")], negate=True))
    assert not row(api, "Payment thanks")["card_payment"]  # eight days later
    assert api.get("/api/card-payments").json() == []


def test_a_row_the_user_confirmed_as_an_expense_is_left_alone(api: TestClient) -> None:
    card = new_card(api)
    commit(api, statement(api, bank_id(api), [("2026-04-10", "Card payment", "-300.00")]))
    pay = row(api, "Card payment")
    api.patch(f"/api/transactions/{pay['id']}", json={"kind": "expense"})
    commit(api, statement(api, card, [("2026-04-11", "Payment thanks", "-300.00")], negate=True))
    assert not row(api, "Card payment")["card_payment"]
    assert row(api, "Card payment")["kind"] == "expense"


def test_only_the_card_with_the_matching_row_is_paired(api: TestClient) -> None:
    first, second = new_card(api, "A"), new_card(api, "B")
    commit(api, statement(api, bank_id(api), [("2026-04-10", "Card payment", "-300.00")]))
    commit(api, statement(api, first, [("2026-04-11", "Shop", "10.00")], negate=True))
    commit(api, statement(api, second, [("2026-04-11", "Payment thanks", "-300.00")], negate=True))
    got = row(api, "Payment thanks")
    assert got["card_payment"] and got["account_id"] == second
    assert not row(api, "Shop")["card_payment"]


def test_undoing_a_pair_from_either_side_frees_both(api: TestClient) -> None:
    month(api, new_card(api))
    card_side = row(api, "Payment thanks")
    assert api.delete(f"/api/card-payments/{card_side['id']}").status_code == 204
    pay, got = row(api, "Card payment"), row(api, "Payment thanks")
    assert (pay["kind"], got["kind"]) == ("expense", "expense")
    assert pay["status"] == got["status"] == "unclassified"
    assert not pay["card_payment"] and not got["card_payment"]
    assert api.delete(f"/api/card-payments/{pay['id']}").status_code == 409


def test_a_rule_does_not_touch_a_paired_row(api: TestClient) -> None:
    month(api, new_card(api))
    api.post("/api/rules", json={"pattern": "Card payment", "kind": "expense"})
    assert row(api, "Card payment")["kind"] == "transfer"
    assert row(api, "Payment thanks")["kind"] == "transfer"


def test_a_rule_that_marks_one_side_a_transfer_pairs_the_next_month(api: TestClient) -> None:
    card = new_card(api)
    commit(api, statement(api, bank_id(api), [("2026-04-10", "Transfer 123", "-300.00")]))
    commit(api, statement(api, card, [("2026-04-11", "Received", "-300.00")], negate=True))
    assert not row(api, "Received")["card_payment"]
    api.post("/api/rules", json={"pattern": "Transfer 123", "kind": "transfer"})
    assert row(api, "Received")["card_payment"] and row(api, "Transfer 123")["card_payment"]


def test_calling_one_side_an_expense_unpairs_and_frees_the_other(api: TestClient) -> None:
    month(api, new_card(api))
    pay = row(api, "Card payment")
    assert api.patch(f"/api/transactions/{pay['id']}", json={"kind": "expense"}).status_code == 200
    pay, got = row(api, "Card payment"), row(api, "Payment thanks")
    assert (pay["kind"], pay["status"], pay["card_payment"]) == ("expense", "confirmed", False)
    assert (got["kind"], got["status"], got["card_payment"]) == ("expense", "unclassified", False)
    assert listing(api)["spending_cents"] == 4_000 + 30_000 + 8_000 - 30_000


def test_reverting_a_statement_frees_the_other_side(api: TestClient) -> None:
    card = new_card(api)
    month(api, card)
    card_statement = next(
        s for s in api.get("/api/statements").json()["items"] if s["account_id"] == card
    )
    assert api.post(f"/api/statements/{card_statement['id']}/revert").status_code == 200
    pay = row(api, "Card payment")
    assert (pay["kind"], pay["card_payment"], pay["status"]) == ("expense", False, "unclassified")
    assert listing(api, account="credit")["total"] == 0


def test_linking_is_checked(api: TestClient) -> None:
    card = new_card(api)
    month(api, card, bank_text="Transfer 123", card_text="Received")
    pay, got, shop = row(api, "Transfer 123"), row(api, "Received"), row(api, "Shop online")
    grocer = row(api, "Grocer")

    def link(b: int, c: int) -> int:
        return api.post("/api/card-payments", json={"bank_id": b, "card_id": c}).status_code

    assert link(pay["id"], shop["id"]) == 409  # amounts differ
    assert link(got["id"], pay["id"]) == 409  # wrong way round
    assert link(grocer["id"], got["id"]) == 409
    assert link(999, got["id"]) == 404
    assert link(pay["id"], got["id"]) == 201
    assert link(pay["id"], got["id"]) == 409  # already paired


def test_a_cash_withdrawal_is_never_a_card_payment(api: TestClient) -> None:
    card = new_card(api)
    commit(api, statement(api, bank_id(api), [("2026-04-10", "Card payment", "-300.00")]))
    pay = row(api, "Card payment")
    api.patch(f"/api/transactions/{pay['id']}", json={"kind": "transfer", "payment_method": "atm"})
    commit(api, statement(api, card, [("2026-04-11", "Payment thanks", "-300.00")], negate=True))
    assert not row(api, "Payment thanks")["card_payment"]
    assert listing(api, account="cash")["total"] == 1  # the cash side is still there
