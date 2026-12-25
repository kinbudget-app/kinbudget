from typing import Any

from fastapi.testclient import TestClient

from kinbudget_api.services.analytics import shift
from tests.helpers import category, manual


def report(api: TestClient, month: str | None = None) -> dict[str, Any]:
    answer = api.get("/api/analytics", params={"month": month} if month else {})
    assert answer.status_code == 200, answer.text
    return answer.json()


def pay(api: TestClient, date: str, cents: int, text: str, **changes: Any) -> None:
    manual(api, date=date, amount_cents=cents, description=text, **changes)


def test_shift_crosses_years() -> None:
    assert shift("2026-01", -1) == "2025-12"
    assert shift("2026-11", 3) == "2027-02"


def test_months_and_categories(api: TestClient) -> None:
    supermarket = category(api, "Supermarket")
    pay(api, "2026-01-10", -4_000, "a", category_id=supermarket)
    pay(api, "2026-03-05", -6_000, "b", category_id=supermarket)
    pay(api, "2026-03-06", 1_000, "refund", category_id=supermarket)
    pay(api, "2026-03-07", -500, "no category")
    pay(api, "2026-03-08", 90_000, "pay", kind="income")
    pay(api, "2026-03-09", -10_000, "atm", kind="transfer", account="bank", payment_method="atm")
    result = report(api, "2026-03")
    assert result["previous"] == "2026-02"
    assert [(m["month"], m["spending_cents"], m["income_cents"]) for m in result["months"]] == [
        ("2026-01", 4_000, 0),
        ("2026-02", 0, 0),
        ("2026-03", 5_500, 90_000),
    ]
    groceries, other = result["categories"]
    assert (groceries["name"], groceries["cents"], groceries["previous_cents"]) == (
        "Groceries",
        5_000,
        0,
    )
    assert groceries["trend_cents"] == [4_000, 0, 5_000]
    assert (other["id"], other["cents"]) == (None, 500)


def test_no_comparison_before_the_first_month(api: TestClient) -> None:
    pay(api, "2026-03-05", -100, "a")
    result = report(api, "2026-03")
    assert result["previous"] is None
    assert result["categories"][0]["previous_cents"] is None
    assert report(api)["month"] == "2026-03"  # newest month with data


def test_empty(api: TestClient) -> None:
    result = report(api, "2026-03")
    assert result["categories"] == [] and result["recurring"] == []


def test_recurring_payments(api: TestClient) -> None:
    for month in ("01", "02", "03"):
        pay(api, f"2026-{month}-03", -999, f"STREAMING 2026/{month}")
        pay(api, f"2026-{month}-04", -100 * int(month) * int(month), "VARIES A LOT")
        for day in ("05", "12", "19"):
            pay(api, f"2026-{month}-{day}", -2_000, "SHOP")
    pay(api, "2026-03-20", -30_000, "once but marked", recurring=True)
    found = report(api, "2026-03")["recurring"]
    assert [(r["name"], r["typical_cents"], r["marked"]) for r in found] == [
        ("once but marked", 30_000, True),
        ("STREAMING", 999, False),
    ]
    assert report(api, "2026-06")["recurring"] == []  # stopped


def test_subscription_creep(api: TestClient) -> None:
    pay(api, "2025-10-02", -800, "OLD PLAN 2025/10")
    for month in ("2025-11", "2025-12", "2026-01", "2026-02", "2026-03"):
        pay(api, f"{month}-02", -800, f"OLD PLAN {month}")
        pay(api, f"{month}-03", -1_299 if month == "2026-03" else -999, f"STREAMING {month}")
    for month in ("2026-01", "2026-02", "2026-03"):
        pay(api, f"{month}-04", -500, f"NEWAPP {month}")
    found = {r["name"]: r for r in report(api, "2026-03")["recurring"]}
    streaming = found["STREAMING"]
    assert streaming["change"] == "up"
    assert (streaming["previous_cents"], streaming["latest_cents"]) == (999, 1_299)
    assert (found["NEWAPP"]["change"], found["NEWAPP"]["first_month"]) == ("new", "2026-01")
    assert found["OLD PLAN"]["change"] is None


def test_nothing_is_new_in_the_ledger_first_months(api: TestClient) -> None:
    for month in ("2026-01", "2026-02", "2026-03"):
        pay(api, f"{month}-04", -500, f"NEWAPP {month}")
    assert report(api, "2026-03")["recurring"][0]["change"] is None


def test_surprises(api: TestClient) -> None:
    supermarket = category(api, "Supermarket")
    restaurants = category(api, "Restaurants")
    pay(api, "2026-01-10", -4_000, "weekly shop", category_id=supermarket)
    pay(api, "2026-02-10", -4_000, "weekly shop", category_id=supermarket)
    pay(api, "2026-03-10", -15_000, "big stock up", category_id=supermarket)
    pay(api, "2026-03-11", -6_000, "normal shop", category_id=supermarket)
    pay(api, "2026-03-12", -8_000, "first dinner out", category_id=restaurants)
    pay(api, "2026-03-13", -3_000, "small lunch", category_id=restaurants)
    pay(api, "2026-03-14", -30_000, "yearly insurance", recurring=True)
    found = report(api, "2026-03")["surprises"]
    assert [(s["cents"], s["typical_cents"]) for s in found] == [(15_000, 4_000), (8_000, None)]
    assert report(api, "2026-01")["surprises"] == []  # nothing to compare with


def test_months_after_the_newest_data_keep_it_in_view(api: TestClient) -> None:
    pay(api, "2025-12-10", -1_000, "a")
    pay(api, "2026-04-10", -2_000, "b")
    months = [m["month"] for m in report(api, "2026-12")["months"]]
    assert (months[0], months[-1], len(months)) == ("2025-12", "2026-12", 13)
    assert len(report(api, "2027-11")["months"]) == 24  # never more than two years
    assert [m["month"] for m in report(api, "2028-06")["months"]] == ["2028-06"]
    # With data in the month itself, it is the usual year.
    pay(api, "2026-12-01", -500, "c")
    assert report(api, "2026-12")["months"][0]["month"] == "2026-04"  # Dec 2025 is out of the year


def test_latest_month_is_the_newest_transaction(api: TestClient) -> None:
    assert report(api, "2026-03")["latest_month"] is None
    pay(api, "2026-04-10", -2_000, "b")
    assert report(api, "2026-03")["latest_month"] == "2026-04"
