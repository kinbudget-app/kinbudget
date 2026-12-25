"""The common shape of a subscription, whatever app it comes from.

An adapter reads one app's own format and returns `Subscription`s. Everything after that (the
comparison with the bank, renewals in the budget) only sees this shape, so a new app needs only a
new adapter.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal, Protocol

import httpx

Unit = Literal["day", "week", "month", "year", "once"]
UNITS: tuple[Unit, ...] = ("day", "week", "month", "year", "once")


class SourceError(ValueError):
    """The service answered, but not with a subscription list this adapter can read."""


@dataclass(frozen=True)
class Subscription:
    name: str
    price_cents: int  # one payment, always positive
    currency: str  # ISO 4217 code, such as EUR
    every: int  # renews every `every` units: every=3, unit="month" is quarterly
    unit: Unit
    next_payment: date | None
    category: str | None
    active: bool


class SubscriptionAdapter(Protocol):
    name: str

    def fetch(self, client: httpx.Client, base_url: str, key: str | None) -> list[Subscription]:
        """Read every subscription. Raises SourceError, or httpx.HTTPError if it cannot be
        reached."""
        ...


def cents(value: object) -> int:
    """A price given as a number or as text, in cents. Floats go through text, so 9.99 is 999."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise SourceError("A price is missing or is not a number.")
    try:
        amount = Decimal(str(value).strip())
    except InvalidOperation as error:
        raise SourceError(f"'{value}' is not a price.") from error
    if not amount.is_finite() or amount < 0:
        raise SourceError(f"'{value}' is not a price.")
    return int((amount * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def day(value: object) -> date | None:
    """A date as YYYY-MM-DD. Empty means none."""
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as error:
        raise SourceError(f"'{value}' is not a date.") from error


def answer_json(response: httpx.Response) -> object:
    if response.status_code in (401, 403):
        raise SourceError("The service refused the API key.")
    if response.status_code != 200:
        raise SourceError(f"The service answered {response.status_code}.")
    try:
        return response.json()
    except ValueError as error:
        raise SourceError("The answer is not JSON.") from error
