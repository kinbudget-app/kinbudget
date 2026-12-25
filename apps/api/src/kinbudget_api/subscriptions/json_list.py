"""Kinbudget's own subscription format, for any service, script or flow that can serve JSON.

GET /api/subscriptions, with the API key (if any) in an X-Api-Key header, answers:

    {"subscriptions": [
        {"name": "Music", "price": "9.99", "currency": "EUR", "every": 1, "unit": "month",
         "next_payment": "2026-05-01", "category": "Leisure", "active": true}
    ]}

Only name, price and unit are required. currency defaults to EUR, every to 1, active to true.
docs/subscriptions.md describes it for people writing such a service.
"""

from typing import Any

import httpx

from kinbudget_api.subscriptions.base import (
    UNITS,
    SourceError,
    Subscription,
    answer_json,
    cents,
    day,
)

PATH = "/api/subscriptions"


class JsonAdapter:
    name = "json"

    def fetch(self, client: httpx.Client, base_url: str, key: str | None) -> list[Subscription]:
        headers = {"X-Api-Key": key} if key else {}
        data = answer_json(client.get(base_url + PATH, headers=headers))
        items = data.get("subscriptions") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise SourceError(f"The answer at {PATH} has no subscriptions list.")
        return [_read(item, number) for number, item in enumerate(items, 1)]


def _read(item: Any, number: int) -> Subscription:
    if not isinstance(item, dict) or not str(item.get("name") or "").strip():
        raise SourceError(f"Subscription {number} has no name.")
    unit = item.get("unit")
    if unit not in UNITS:
        raise SourceError(f"Subscription {number}: unit must be one of {', '.join(UNITS)}.")
    every = item.get("every", 1)
    if not isinstance(every, int) or isinstance(every, bool) or not 1 <= every <= 100:
        raise SourceError(f"Subscription {number}: every must be a whole number from 1 to 100.")
    currency = str(item.get("currency") or "EUR").upper()
    if len(currency) != 3 or not currency.isalpha():
        raise SourceError(f"Subscription {number}: currency must be a code such as EUR.")
    return Subscription(
        name=str(item["name"]).strip()[:200],
        price_cents=cents(item.get("price")),
        currency=currency,
        every=every,
        unit=unit,
        next_payment=day(item.get("next_payment")),
        category=str(item["category"])[:100] if item.get("category") else None,
        active=item.get("active", True) is not False,
    )
