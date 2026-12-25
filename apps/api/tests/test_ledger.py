from fastapi.testclient import TestClient

from kinbudget_api.services.ledger import suggest_pattern
from tests.helpers import add, balances, category, listing, manual, one
from tests.pdfs import march


def patch(api: TestClient, key: int, status: int = 200, **changes: object) -> dict[str, object]:
    answer = api.patch(f"/api/transactions/{key}", json=changes)
    assert answer.status_code == status, answer.text
    return answer.json()


def test_cash_is_not_counted_twice(api: TestClient) -> None:
    """Withdraw 100, spend 30 in cash: spending is 30 and 70 is left."""
    manual(api, account="bank", amount_cents=-10_000, kind="transfer", payment_method="atm")
    manual(api, amount_cents=-3_000)
    assert listing(api)["spending_cents"] == 3_000
    assert balances(api)["cash"] == 7_000


def test_refund_reduces_spending_not_income(api: TestClient) -> None:
    manual(api, amount_cents=-5_000)
    manual(api, amount_cents=2_000, kind="expense")
    result = listing(api)
    assert (result["spending_cents"], result["income_cents"]) == (3_000, 0)


def test_changing_a_withdrawal_keeps_cash_in_step(api: TestClient) -> None:
    add(api, march())
    item = one(api, "LEVANTAMENTO")
    assert balances(api)["cash"] == 10_000
    patch(api, item["id"], kind="expense", payment_method="debit_card")
    assert balances(api)["cash"] == 0
    patch(api, item["id"], kind="transfer", payment_method="atm")
    assert balances(api)["cash"] == 10_000
    mirror = next(i for i in listing(api, account="cash")["items"])
    patch(api, mirror["id"], status=409, notes="x")
    assert api.delete(f"/api/transactions/{mirror['id']}").status_code == 409


def test_transfers_never_count(api: TestClient) -> None:
    add(api, march())
    before = listing(api)
    salary = one(api, "EMPRESA FICTICIA")
    patch(api, salary["id"], kind="transfer")
    assert listing(api)["income_cents"] == before["income_cents"] - 200_000


def test_bank_facts_cannot_be_changed(api: TestClient) -> None:
    add(api, march())
    item = one(api, "PESSOA INVENTADA")
    for change in ({"amount_cents": -1}, {"date": "2026-01-01"}, {"description": "x"}):
        patch(api, item["id"], status=409, **change)
    assert api.delete(f"/api/transactions/{item['id']}").status_code == 409


def test_invalid_entries_are_rejected(api: TestClient) -> None:
    manual(api, status=422, amount_cents=0)
    manual(api, status=422, kind="income", amount_cents=-5)
    manual(api, status=422, kind="transfer")
    manual(api, status=404, category_id=9999)


def rule(api: TestClient, status: int = 201, **changes: object) -> dict[str, object]:
    answer = api.post("/api/rules", json={"pattern": "MERCADO AZUL"} | changes)
    assert answer.status_code == status, answer.text
    return answer.json()


def test_rule_applies_now_and_to_the_next_statement(api: TestClient) -> None:
    add(api, march())
    groceries = category(api, "Supermarket")
    saved = rule(api, merchant="Mercado Azul", category_id=groceries)
    assert saved["changed"] == 3
    items = listing(api, q="MERCADO AZUL")["items"]
    assert {i["status"] for i in items} == {"auto"} and all(i["non_discretionary"] for i in items)
    april = march(
        number=8,
        period=("01/04/2026", "30/04/2026"),
        opening=march().closing,
        rows=[("10/04/2026", "Mercado  Azul", -2_000)],
    )
    add(api, april)
    assert listing(api, start="2026-04-01")["items"][0]["category_id"] == groceries


def test_rules_never_change_confirmed_transactions(api: TestClient) -> None:
    add(api, march())
    item = listing(api, q="MERCADO AZUL")["items"][0]
    other = category(api, "Bakery")
    patch(api, item["id"], category_id=other)
    preview = api.post("/api/rules/preview", json={"pattern": "MERCADO AZUL", "kind": "expense"})
    assert preview.json()["matching"] == 3 and preview.json()["confirmed"] == 1
    assert rule(api, category_id=category(api, "Supermarket"))["changed"] == 2
    items = {i["id"]: i for i in listing(api, q="MERCADO AZUL")["items"]}
    assert items[item["id"]]["category_id"] == other


def test_lower_priority_number_wins(api: TestClient) -> None:
    add(api, march())
    rule(api, category_id=category(api, "Restaurants"), priority=50)
    rule(api, category_id=category(api, "Supermarket"), priority=60, payment_method="mb_way")
    item = listing(api, q="MERCADO AZUL")["items"][0]
    assert item["category_id"] == category(api, "Restaurants")
    assert item["payment_method"] == "mb_way"  # filled in by the later rule


def test_deleting_a_rule_undoes_it(api: TestClient) -> None:
    add(api, march())
    saved = rule(api, category_id=category(api, "Supermarket"))
    api.delete(f"/api/rules/{saved['rule']['id']}")  # type: ignore[index]
    assert {i["status"] for i in listing(api, q="MERCADO AZUL")["items"]} == {"unclassified"}


def test_rule_must_do_something(api: TestClient) -> None:
    rule(api, status=422)


def test_pattern_suggestion_drops_references() -> None:
    assert suggest_pattern("LOJA EXEMPLO 35100170") == "LOJA EXEMPLO"
    assert suggest_pattern("12345") == "12345"


def test_bulk_update_is_all_or_nothing(api: TestClient) -> None:
    add(api, march())
    ids = [i["id"] for i in listing(api, q="MERCADO")["items"]]
    changes = {"category_id": category(api, "Supermarket")}
    bad = api.post("/api/transactions/bulk", json={"ids": [*ids, 9999], "changes": changes})
    assert bad.status_code == 404
    assert {i["status"] for i in listing(api, q="MERCADO")["items"]} == {"unclassified"}
    assert api.post("/api/transactions/bulk", json={"ids": ids, "changes": changes}).is_success
    assert listing(api, category_id=category(api, "Groceries"))["total"] == 3  # parent includes


def test_category_rules(api: TestClient) -> None:
    child, parent = category(api, "Bakery"), category(api, "Groceries")
    assert api.delete(f"/api/categories/{parent}").status_code == 409
    nested = api.post("/api/categories", json={"name": "Too deep", "parent_id": child})
    assert nested.status_code == 422
    assert api.delete(f"/api/categories/{child}").status_code == 204
