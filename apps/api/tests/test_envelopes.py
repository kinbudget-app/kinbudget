from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import balances, category, manual


def plan(api: TestClient, month: str, name: str, cents: int, status: int = 204) -> None:
    answer = api.put(f"/api/envelopes/{month}/{category(api, name)}", json={"amount_cents": cents})
    assert answer.status_code == status, answer.text


def report(api: TestClient, month: str) -> dict[str, Any]:
    answer = api.get("/api/envelopes", params={"month": month})
    assert answer.status_code == 200, answer.text
    return answer.json()


def envelope(result: dict[str, Any], name: str) -> dict[str, Any]:
    rows = [r for g in result["groups"] for r in g["rows"] if r["name"] == name]
    assert len(rows) == 1, name
    return rows[0]


def spend(api: TestClient, date: str, cents: int, name: str | None = None, **changes: Any) -> None:
    extra = {"category_id": category(api, name)} if name else {}
    manual(
        api, date=date, amount_cents=cents, description=f"test {date} {cents}", **extra, **changes
    )


def earn(api: TestClient, date: str, cents: int) -> None:
    manual(api, date=date, amount_cents=cents, description="pay", kind="income")


def test_a_month_of_planned_and_spent(api: TestClient) -> None:
    earn(api, "2026-03-01", 100_000)
    plan(api, "2026-03", "Supermarket", 30_000)
    plan(api, "2026-03", "Restaurants", 10_000)
    spend(api, "2026-03-05", -12_000, "Supermarket")
    spend(api, "2026-03-06", 2_000, "Supermarket")  # a refund gives money back to the envelope
    spend(api, "2026-03-07", -15_000, "Restaurants")
    spend(api, "2026-03-08", -500)  # no category
    manual(api, date="2026-03-09", amount_cents=-10_000, description="atm", kind="transfer",
           account="bank", payment_method="atm")  # fmt: skip

    result = report(api, "2026-03")
    assert envelope(result, "Supermarket") | {} == {
        "category_id": category(api, "Supermarket"),
        "name": "Supermarket",
        "non_discretionary": True,
        "carried_cents": 0,
        "planned_cents": 30_000,
        "activity_cents": -10_000,
        "available_cents": 20_000,
    }
    restaurants = envelope(result, "Restaurants")
    assert (restaurants["activity_cents"], restaurants["available_cents"]) == (-15_000, -5_000)

    # The withdrawal is a transfer and the pay is income: neither is envelope activity.
    assert result["activity_cents"] == -25_000
    assert result["planned_cents"] == 40_000
    assert result["income_cents"] == 100_000
    assert result["overspent_cents"] == 5_000
    assert result["to_assign_cents"] == 60_000
    assert result["uncategorised_cents"] == -500
    assert result["non_discretionary"] == {"planned_cents": 30_000, "activity_cents": -10_000}
    assert result["discretionary"] == {"planned_cents": 10_000, "activity_cents": -15_000}


def test_money_left_carries_on_but_overspending_does_not(api: TestClient) -> None:
    earn(api, "2026-03-01", 100_000)
    plan(api, "2026-03", "Supermarket", 30_000)
    plan(api, "2026-03", "Restaurants", 10_000)
    spend(api, "2026-03-05", -12_000, "Supermarket")
    spend(api, "2026-03-07", -15_000, "Restaurants")
    plan(api, "2026-04", "Supermarket", 5_000)

    march, april = report(api, "2026-03"), report(api, "2026-04")
    assert march["to_assign_cents"] == 60_000

    supermarket = envelope(april, "Supermarket")
    assert (supermarket["carried_cents"], supermarket["available_cents"]) == (18_000, 23_000)
    # The 50.00 overspent on restaurants is gone from the envelope and taken from to assign.
    restaurants = envelope(april, "Restaurants")
    assert (restaurants["carried_cents"], restaurants["available_cents"]) == (0, 0)
    assert april["to_assign_cents"] == 100_000 - (30_000 + 10_000 + 5_000) - 5_000
    assert april["income_cents"] == 0


def test_planning_more_than_the_income_makes_to_assign_negative(api: TestClient) -> None:
    earn(api, "2026-03-01", 10_000)
    plan(api, "2026-03", "Supermarket", 12_500)
    assert report(api, "2026-03")["to_assign_cents"] == -2_500


def test_before_any_plan_only_the_month_itself_counts(api: TestClient) -> None:
    earn(api, "2026-01-01", 50_000)
    earn(api, "2026-03-01", 20_000)
    plan(api, "2026-03", "Supermarket", 5_000)
    assert report(api, "2026-03")["to_assign_cents"] == 15_000  # January is before the plan
    assert report(api, "2026-01")["to_assign_cents"] == 50_000


def test_groups_hide_income_and_show_sub_categories(api: TestClient) -> None:
    result = report(api, "2026-03")
    names = [g["name"] for g in result["groups"]]
    assert "Income" not in names and "Groceries" in names
    groceries = next(g for g in result["groups"] if g["name"] == "Groceries")
    assert [r["name"] for r in groceries["rows"]] == ["Supermarket", "Butcher and market", "Bakery"]
    # "Other" has nothing inside it, so it is an envelope on its own.
    other = next(g for g in result["groups"] if g["name"] == "Other")
    assert [r["category_id"] for r in other["rows"]] == [other["id"]]


def test_spending_recorded_on_a_group_itself_gets_its_own_row(api: TestClient) -> None:
    spend(api, "2026-03-05", -700, "Groceries")
    groceries = next(g for g in report(api, "2026-03")["groups"] if g["name"] == "Groceries")
    assert groceries["rows"][0]["name"] == "Groceries"
    assert groceries["rows"][0]["category_id"] == groceries["id"]
    assert groceries["activity_cents"] == -700


def test_group_totals_add_up_their_rows(api: TestClient) -> None:
    plan(api, "2026-03", "Supermarket", 30_000)
    plan(api, "2026-03", "Bakery", 2_000)
    spend(api, "2026-03-05", -1_000, "Bakery")
    groceries = next(g for g in report(api, "2026-03")["groups"] if g["name"] == "Groceries")
    assert (groceries["planned_cents"], groceries["activity_cents"]) == (32_000, -1_000)
    assert groceries["available_cents"] == 31_000


def test_changing_and_removing_a_plan(api: TestClient) -> None:
    plan(api, "2026-03", "Supermarket", 30_000)
    plan(api, "2026-03", "Supermarket", 25_000)
    assert envelope(report(api, "2026-03"), "Supermarket")["planned_cents"] == 25_000
    plan(api, "2026-03", "Supermarket", 0)
    assert envelope(report(api, "2026-03"), "Supermarket")["planned_cents"] == 0


def test_plan_is_checked(api: TestClient) -> None:
    plan(api, "2026-03", "Salary", 1_000, status=422)  # income is not an envelope
    plan(api, "2026-03", "Supermarket", -1, status=422)
    plan(api, "2026-13", "Supermarket", 1, status=422)
    assert api.put("/api/envelopes/2026-03/99999", json={"amount_cents": 1}).status_code == 404


def test_copy_the_previous_plan_without_overwriting(api: TestClient) -> None:
    plan(api, "2026-03", "Supermarket", 30_000)
    plan(api, "2026-03", "Restaurants", 10_000)
    plan(api, "2026-04", "Restaurants", 7_000)
    assert api.post("/api/envelopes/2026-04/copy-previous").json() == {"count": 1}
    april = report(api, "2026-04")
    assert envelope(april, "Supermarket")["planned_cents"] == 30_000
    assert envelope(april, "Restaurants")["planned_cents"] == 7_000
    assert api.post("/api/envelopes/2026-04/copy-previous").json() == {"count": 0}


def test_a_category_inherits_income_from_its_group(api: TestClient) -> None:
    group = api.post("/api/categories", json={"name": "Side work", "is_income": True}).json()
    child = api.post("/api/categories", json={"name": "Tutoring", "parent_id": group["id"]}).json()
    assert child["is_income"] is True
    names = {r["name"] for g in report(api, "2026-03")["groups"] for r in g["rows"]}
    assert "Tutoring" not in names

    api.put(f"/api/categories/{group['id']}", json={"name": "Side work", "is_income": False})
    child = next(c for c in api.get("/api/categories").json() if c["id"] == child["id"])
    assert child["is_income"] is False


def test_deleting_an_unused_category_removes_its_plans(api: TestClient) -> None:
    new = api.post("/api/categories", json={"name": "Pets"}).json()
    assert (
        api.put(f"/api/envelopes/2026-03/{new['id']}", json={"amount_cents": 500}).status_code
        == 204
    )
    assert api.delete(f"/api/categories/{new['id']}").status_code == 204
    assert report(api, "2026-03")["planned_cents"] == 0


def test_account_balance_is_a_start_plus_what_happened(api: TestClient) -> None:
    api.patch("/api/accounts/cash", json={"opening_cents": 10_000})
    spend(api, "2026-03-05", -3_000)
    cash = next(a for a in api.get("/api/accounts").json() if a["type"] == "cash")
    assert (cash["base_cents"], cash["movements_cents"], cash["balance_cents"]) == (
        10_000,
        -3_000,
        7_000,
    )
    assert balances(api)["bank"] is None
    bank = next(a for a in api.get("/api/accounts").json() if a["type"] == "bank")
    assert (bank["base_cents"], bank["movements_cents"]) == (None, 0)


def test_typical_income_is_the_median_of_earlier_months(api: TestClient) -> None:
    earn(api, "2026-01-25", 100_000)
    earn(api, "2026-02-25", 300_000)
    earn(api, "2026-03-25", 120_000)
    result = report(api, "2026-04")
    assert (result["income_cents"], result["typical_income_cents"]) == (0, 120_000)
    assert report(api, "2026-01")["typical_income_cents"] == 0


def test_fill_from_history_plans_empty_envelopes(api: TestClient) -> None:
    spend(api, "2026-01-05", -10_000, "Supermarket")
    spend(api, "2026-02-05", -20_000, "Supermarket")
    spend(api, "2026-02-06", -1_234, "Restaurants")
    earn(api, "2026-03-01", 50_000)
    plan(api, "2026-04", "Restaurants", 7_000)
    answer = api.post("/api/envelopes/2026-04/fill-from-history")
    assert answer.json() == {"count": 1}
    result = report(api, "2026-04")
    assert envelope(result, "Supermarket")["planned_cents"] == 10_000
    assert envelope(result, "Restaurants")["planned_cents"] == 7_000  # already planned: kept
    assert api.post("/api/envelopes/2026-04/fill-from-history").json() == {"count": 0}


def test_fill_from_history_counts_only_months_with_data(api: TestClient) -> None:
    spend(api, "2026-03-05", -1_234, "Restaurants")
    api.post("/api/envelopes/2026-04/fill-from-history")
    assert envelope(report(api, "2026-04"), "Restaurants")["planned_cents"] == 1_300  # rounded up
