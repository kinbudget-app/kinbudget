"""Wallos, a self-hosted subscription tracker: https://github.com/ellite/Wallos

Two calls, both with the API key as a query parameter, which is how Wallos takes it:
  /api/currencies/get_currencies.php      currency ids and codes
  /api/subscriptions/get_subscriptions.php every subscription of the key's user
Prices are taken in their own currency. Wallos can convert them, but only when it has exchange
rates, and the answer does not say whether it did.
"""

from typing import Any

import httpx

from kinbudget_api.subscriptions.base import (
    SourceError,
    Subscription,
    Unit,
    answer_json,
    cents,
    day,
)

# Wallos's billing cycles, by id.
CYCLES: dict[int, Unit] = {1: "day", 2: "week", 3: "month", 4: "year", 5: "once"}


def _call(client: httpx.Client, url: str, key: str) -> dict[str, Any]:
    data = answer_json(client.get(url, params={"api_key": key}))
    if not isinstance(data, dict):
        raise SourceError("This does not look like Wallos.")
    if data.get("success") is not True:
        # Wallos says what went wrong in the title, for example "Invalid API key".
        title = data.get("title")
        raise SourceError(f"Wallos: {title}" if isinstance(title, str) else "Wallos refused.")
    return data


class WallosAdapter:
    name = "wallos"

    def fetch(self, client: httpx.Client, base_url: str, key: str | None) -> list[Subscription]:
        if not key:
            raise SourceError("Wallos needs an API key. It is in Wallos under Profile, API Key.")
        currencies = _call(client, f"{base_url}/api/currencies/get_currencies.php", key)
        codes = {
            item.get("id"): str(item.get("code", "")).upper()
            for item in currencies.get("currencies") or []
            if isinstance(item, dict)
        }
        listing = _call(client, f"{base_url}/api/subscriptions/get_subscriptions.php", key)
        found = listing.get("subscriptions")
        if not isinstance(found, list):
            raise SourceError("This does not look like Wallos.")
        return [_read(item, codes) for item in found if isinstance(item, dict)]


def _read(item: dict[str, Any], codes: dict[object, str]) -> Subscription:
    unit = CYCLES.get(item.get("cycle"))  # type: ignore[arg-type]
    if unit is None:
        raise SourceError(f"Unknown billing cycle for {item.get('name')}.")
    every = item.get("frequency") or 1
    return Subscription(
        name=str(item.get("name") or "").strip() or "Unnamed",
        price_cents=cents(item.get("price")),
        currency=codes.get(item.get("currency_id"), "") or "?",
        every=every if isinstance(every, int) and every > 0 else 1,
        unit=unit,
        next_payment=day(item.get("next_payment")),
        category=item.get("category_name") or None,
        active=not item.get("inactive"),
    )
