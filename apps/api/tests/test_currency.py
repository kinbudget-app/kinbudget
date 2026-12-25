"""The household's currency: chosen once in Settings, never converted."""

import pytest
from fastapi.testclient import TestClient

from kinbudget_api.importers import csv_file
from tests.helpers import manual, upload
from tests.pdfs import march
from tests.test_csv import SINGLE, send
from tests.test_subscriptions import add, fake, report, wallos_item

SINGLE_MAP = {
    "delimiter": ",", "date": 0, "description": [1], "amounts": "amount", "amount": 2,
    "date_format": "%Y-%m-%d", "decimal": ".",
}  # fmt: skip


def use(api: TestClient, currency: str, locale: str = "en-IE") -> None:
    body = {"currency": currency, "number_locale": locale}
    answer = api.put("/api/settings/money", json=body)
    assert answer.status_code == 200, answer.text


def test_euros_until_changed(api: TestClient) -> None:
    money = api.get("/api/settings/money").json()
    assert (money["currency"], money["number_locale"], money["has_transactions"]) == (
        "EUR",
        "en-IE",
        False,
    )
    assert {"EUR", "USD", "GBP", "CHF"} <= set(money["currencies"])
    use(api, "CHF", "de-CH")
    manual(api, date="2026-03-10", amount_cents=-1_000, description="SHOP")
    money = api.get("/api/settings/money").json()
    assert (money["currency"], money["number_locale"], money["has_transactions"]) == (
        "CHF",
        "de-CH",
        True,
    )


@pytest.mark.parametrize(
    "body",
    [{"currency": "JPY", "number_locale": "en-IE"}, {"currency": "EUR", "number_locale": "xx"}],
)
def test_only_listed_choices(api: TestClient, body: dict[str, str]) -> None:
    assert api.put("/api/settings/money", json=body).status_code == 422


def test_needs_a_login(anonymous: TestClient) -> None:
    assert anonymous.get("/api/settings/money").status_code == 401


@pytest.mark.parametrize(
    ("text", "currency", "cents"),
    [
        ("$12.50", "USD", 1_250),
        ("US$ 3.20", "USD", 320),
        ("12.50 USD", "USD", 1_250),
        ("CHF 1'234.50", "CHF", 123_450),
        ("1’234.50", "CHF", 123_450),
        ("£7.00", "GBP", 700),
        ("12.00 kr", "SEK", 1_200),
        ("€3.20", "EUR", 320),
    ],
)
def test_signs_of_the_household_currency_are_read(text: str, currency: str, cents: int) -> None:
    assert csv_file.parse_money(text, ".", currency) == cents


@pytest.mark.parametrize(
    ("text", "currency"), [("$12.50", "EUR"), ("€3.20", "USD"), ("12 GBP", "EUR")]
)
def test_another_currency_is_refused(text: str, currency: str) -> None:
    with pytest.raises(csv_file.ForeignCurrency):
        csv_file.parse_money(text, ".", currency)


def test_a_csv_in_another_currency_is_not_imported(api: TestClient) -> None:
    dollars = SINGLE.replace(",-12.50", ",$-12.50")
    answer = send(api, dollars, SINGLE_MAP, status=422)
    assert "marked $, but the household uses EUR" in answer["detail"]
    use(api, "USD")
    send(api, dollars, SINGLE_MAP)


def test_a_euro_pdf_needs_a_euro_household(api: TestClient) -> None:
    use(api, "GBP")
    answer = upload(api, march(), status=422)
    assert "in EUR, but the household uses GBP" in answer["detail"]


def test_subscriptions_count_the_household_currency(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake(
        monkeypatch,
        [wallos_item("StreamFlix", 9.99), wallos_item("NewsDaily", 7, currency_id=2)],
    )
    add(api)
    use(api, "USD")
    result = report(api)
    assert (result["renewals_cents"], result["other_currencies"]) == (700, 1)
