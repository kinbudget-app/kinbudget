"""Subscriptions plugins: Wallos and the generic JSON list, set against the bank."""

import datetime as dt
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from kinbudget_api.services import plugins
from kinbudget_api.services.subscriptions import payments_between
from kinbudget_api.subscriptions import Subscription
from tests.helpers import category, manual

KEY = "test-key"
CURRENCIES = [{"id": 1, "code": "EUR"}, {"id": 2, "code": "USD"}]


def wallos_item(name: str, price: Any, cycle: int = 3, **extra: Any) -> dict[str, Any]:
    return {
        "name": name,
        "price": price,
        "currency_id": 1,
        "cycle": cycle,
        "frequency": 1,
        "next_payment": "2026-03-15",
        "inactive": 0,
        "category_name": "Entertainment",
    } | extra


WALLOS = [
    wallos_item("StreamFlix", 9.99),
    wallos_item("CloudBox", 99, cycle=4, next_payment="2026-11-02"),
    wallos_item("TuneBox", "4.99", inactive=1),
    wallos_item("NewsDaily", 7, currency_id=2),
]


def fake(monkeypatch: pytest.MonkeyPatch, answer: Any) -> None:
    """Stands in for Wallos, or for a JSON list when `answer` is not a list."""

    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/api/") and path.endswith(".php"):
            if request.url.params.get("api_key") != KEY:
                return httpx.Response(200, json={"success": False, "title": "Invalid API key"})
            if path.endswith("get_currencies.php"):
                body = {"success": True, "main_currency": 1, "currencies": CURRENCIES}
                return httpx.Response(200, json=body)
            return httpx.Response(200, json={"success": True, "subscriptions": answer})
        if path == "/api/subscriptions":
            return httpx.Response(200, json=answer)
        return httpx.Response(404)

    client = lambda: httpx.Client(transport=httpx.MockTransport(handle))  # noqa: E731
    monkeypatch.setattr(plugins, "_client", client)


def add(api: TestClient, adapter: str = "wallos", key: str | None = KEY) -> dict[str, Any]:
    body = {
        "name": f"Subs {adapter}",
        "kind": "subscriptions",
        "adapter": adapter,
        "namespace": "default",
        "service": "subs",
        "port": 8282,
    } | ({"api_key": key} if key else {})
    made = api.post("/api/plugins", json=body)
    assert made.status_code == 201, made.text
    used = api.patch(f"/api/plugins/{made.json()['id']}", json={"in_use": True})
    assert used.status_code == 200, used.text
    return used.json()  # type: ignore[no-any-return]


def charge(api: TestClient, months: list[str], text: str, cents: int) -> None:
    for month in months:
        manual(api, date=f"{month}-10", amount_cents=-cents, description=text)


def report(api: TestClient, month: str = "2026-03") -> dict[str, Any]:
    answer = api.get("/api/subscriptions", params={"month": month})
    assert answer.status_code == 200, answer.text
    return answer.json()  # type: ignore[no-any-return]


MONTHS = ["2026-01", "2026-02", "2026-03"]


def test_wallos_against_the_bank(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, WALLOS)
    charge(api, MONTHS, "STREAMFLIX.COM", 999)
    charge(api, MONTHS, "TUNEBOX", 499)
    charge(api, MONTHS, "GYM FIT", 3_500)
    rent = category(api, "Rent or mortgage")  # a need: repeats, but is not a subscription
    for month in MONTHS:
        manual(api, date=f"{month}-01", amount_cents=-90_000, description="RENT", category_id=rent)
    plugin = add(api)
    assert (plugin["adapter"], plugin["has_key"], plugin["in_use"]) == ("wallos", True, True)

    result = report(api)
    assert result["source"]["name"] == "Subs wallos" and result["error"] is None
    status = {item["name"]: item["status"] for item in result["items"]}
    assert status == {
        "StreamFlix": "charged",
        "CloudBox": "not_due",  # yearly: not expected every month
        "TuneBox": "still_charged",  # cancelled in Wallos, still taken by the bank
        "NewsDaily": "not_charged",
    }
    assert [u["name"] for u in result["untracked"]] == ["GYM FIT"]
    renewals = [(r["name"], r["date"], r["currency"]) for r in result["renewals"]]
    assert renewals == [
        ("NewsDaily", "2026-03-15", "USD"),
        ("StreamFlix", "2026-03-15", "EUR"),
    ]
    assert result["renewals_cents"] == 999  # only euros are added up
    assert result["per_year_cents"] == 999 * 12 + 9_900  # USD and cancelled left out
    assert result["other_currencies"] == 1
    assert report(api, "2026-11")["renewals_cents"] == 999 + 9_900


def test_a_changed_price_is_flagged(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, WALLOS)
    charge(api, MONTHS[:2], "STREAMFLIX", 999)
    charge(api, MONTHS[2:], "STREAMFLIX", 1_299)
    add(api)
    item = next(i for i in report(api)["items"] if i["name"] == "StreamFlix")
    assert (item["status"], item["charged_cents"]) == ("price_differs", 1_299)


def test_too_little_history_says_unknown(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, WALLOS)
    charge(api, MONTHS[2:], "OTHER", 100)
    add(api)
    assert {i["status"] for i in report(api)["items"] if i["active"]} == {"unknown", "not_due"}


def test_a_wrong_key_is_reported(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, WALLOS)
    plugin = add(api, key="wrong")
    result = report(api)
    assert (result["error"], result["items"]) == ("Wallos: Invalid API key", [])
    probe = api.post(f"/api/plugins/{plugin['id']}/test").json()
    assert (probe["ready"], probe["error"]) == (False, "Wallos: Invalid API key")


def test_testing_counts_what_it_found(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake(monkeypatch, WALLOS)
    plugin = add(api)
    probe = api.post(f"/api/plugins/{plugin['id']}/test").json()
    assert (probe["ready"], probe["found"]) == (True, 4)


def test_no_plugin_in_use(api: TestClient) -> None:
    result = report(api)
    assert (result["source"], result["items"], result["renewals"]) == (None, [], [])


def test_the_json_list(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    listing = {
        "subscriptions": [
            {"name": "Music", "price": "9.99", "unit": "month", "next_payment": "2026-03-01"},
            {"name": "Domain", "price": 12, "unit": "year", "every": 2, "currency": "eur"},
        ]
    }
    fake(monkeypatch, listing)
    add(api, adapter="json", key=None)
    items = report(api)["items"]
    assert [(i["name"], i["price_cents"], i["currency"], i["every"]) for i in items] == [
        ("Music", 999, "EUR", 1),
        ("Domain", 1_200, "EUR", 2),
    ]
    assert items[1]["per_year_cents"] == 600


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        ({"name": "X", "price": 1, "unit": "fortnight"}, "unit must be one of"),
        ({"name": "X", "price": -1, "unit": "month"}, "is not a price"),
        ({"price": 1, "unit": "month"}, "has no name"),
        ({"name": "X", "price": 1, "unit": "month", "every": 0}, "every must be"),
    ],
)
def test_the_json_list_is_checked(
    api: TestClient, monkeypatch: pytest.MonkeyPatch, bad: dict[str, Any], message: str
) -> None:
    fake(monkeypatch, {"subscriptions": [bad]})
    add(api, adapter="json", key=None)
    assert message in report(api)["error"]


def test_the_kind_and_the_adapter_go_together(api: TestClient) -> None:
    base = {"name": "P", "namespace": "default", "service": "s", "port": 1}
    assert api.post("/api/plugins", json=base | {"kind": "subscriptions"}).status_code == 422
    assert api.post("/api/plugins", json=base | {"adapter": "wallos"}).status_code == 422


def sub(unit: str, every: int = 1, start: str = "2026-01-31", active: bool = True) -> Subscription:
    return Subscription("S", 100, "EUR", every, unit, dt.date.fromisoformat(start), None, active)  # type: ignore[arg-type]


def between(item: Subscription, first: str, last: str) -> list[str]:
    days = payments_between(item, dt.date.fromisoformat(first), dt.date.fromisoformat(last))
    return [d.isoformat() for d in days]


def test_payment_dates() -> None:
    # The 31st comes back after a short month.
    assert between(sub("month"), "2026-02-01", "2026-03-31") == ["2026-02-28", "2026-03-31"]
    # Months before the next payment count too.
    assert between(sub("month"), "2025-11-01", "2025-11-30") == ["2025-11-30"]
    assert between(sub("week", start="2026-03-02"), "2026-03-01", "2026-03-31") == [
        "2026-03-02", "2026-03-09", "2026-03-16", "2026-03-23", "2026-03-30",
    ]  # fmt: skip
    assert between(sub("year", 2), "2028-01-01", "2028-12-31") == ["2028-01-31"]
    assert between(sub("year", 2), "2027-01-01", "2027-12-31") == []
    assert between(sub("once"), "2026-01-01", "2026-01-31") == ["2026-01-31"]
    assert between(sub("month", active=False), "2026-01-01", "2026-12-31") == []
