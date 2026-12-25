"""The household's subscriptions, from the subscriptions plugin in use, set against the bank.

The plugin says what the household thinks it pays for. The ledger's recurring payments say what
the bank actually charged. Each subscription is matched to a recurring payment by name, which
shows what was forgotten (charged but not tracked), what was cancelled but is still charged, and
prices that changed. Renewals in a month come from each subscription's next payment and cycle.
"""

import calendar
import datetime as dt
import math
import re
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from kinbudget_api.models import Adapter, Category, Plugin, PluginKind
from kinbudget_api.services import analytics, app_settings, ledger, plugins
from kinbudget_api.subscriptions import ADAPTERS, SourceError, Subscription

# A charge this far from the listed price is a different price.
PRICE_TOLERANCE = 0.05
PRICE_TOLERANCE_MIN_CENTS = 100
# The bank's recurring payments need this many months before a missing charge means anything.
HISTORY_MONTHS = analytics.RECURRING_MIN_MONTHS
PAYMENTS_A_YEAR = {"day": 365, "week": 52, "month": 12, "year": 1, "once": 0}

Status = Literal[
    "charged", "price_differs", "not_charged", "not_due", "unknown",
    "still_charged", "cancelled", "once",
]  # fmt: skip


@dataclass
class Source:
    plugin: Plugin | None
    items: list[Subscription]
    error: str | None = None


def _read(target: plugins.Target, adapter: Adapter | None, key: str | None) -> list[Subscription]:
    if adapter is None:
        raise SourceError("Choose which app this is.")
    plugins.check_target(target)
    with plugins.http_client() as client:
        return list(ADAPTERS[adapter].fetch(client, plugins.base_url(target), key))


def fetch(session: Session) -> Source:
    """The subscriptions plugin in use and its list. Never raises: a failure is in `error`."""
    plugin = plugins.in_use(session, PluginKind.SUBSCRIPTIONS)
    if plugin is None:
        return Source(None, [])
    try:
        return Source(plugin, _read(plugin, plugin.adapter, plugin.api_key))
    except (plugins.PluginError, SourceError) as error:
        return Source(plugin, [], str(error))
    except httpx.HTTPError:
        return Source(plugin, [], "The service cannot be reached.")


def probe(target: plugins.Target, adapter: Adapter | None, key: str | None) -> plugins.Probe:
    """Read the list once, to test a subscriptions plugin. Never raises."""
    try:
        found = _read(target, adapter, key)
    except (plugins.PluginError, SourceError) as error:
        return plugins.Probe(reachable=True, error=str(error))
    except httpx.HTTPError as error:
        return plugins.unreachable(error)
    return plugins.Probe(reachable=True, ready=True, found=len(found))


# --- Dates ------------------------------------------------------------------------------------


def _add_months(day: dt.date, months: int) -> dt.date:
    year, index = divmod(day.year * 12 + day.month - 1 + months, 12)
    last = calendar.monthrange(year, index + 1)[1]
    return dt.date(year, index + 1, min(day.day, last))


def _nth(item: Subscription, anchor: dt.date, k: int) -> dt.date:
    """The payment k cycles from the anchor, counted from the anchor each time so that a payment
    on the 31st comes back to the 31st after a short month."""
    steps = k * item.every
    if item.unit == "day":
        return anchor + dt.timedelta(days=steps)
    if item.unit == "week":
        return anchor + dt.timedelta(weeks=steps)
    return _add_months(anchor, steps * (12 if item.unit == "year" else 1))


def payments_between(item: Subscription, first: dt.date, last: dt.date) -> list[dt.date]:
    """Every payment date of an active subscription from `first` to `last`, both included."""
    anchor = item.next_payment
    if not item.active or anchor is None:
        return []
    if item.unit == "once":
        return [anchor] if first <= anchor <= last else []
    days = 365.25 / PAYMENTS_A_YEAR[item.unit] * item.every
    k = math.floor((first - anchor).days / days) - 1
    found: list[dt.date] = []
    while (when := _nth(item, anchor, k)) <= last:
        if when >= first:
            found.append(when)
        k += 1
    return found


def per_year_cents(item: Subscription) -> int:
    return round(item.price_cents * PAYMENTS_A_YEAR[item.unit] / item.every)


# --- Matching with the bank ---------------------------------------------------------------------


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", ledger.normalise(name))


def _same(a: str, b: str) -> bool:
    return bool(a and b) and min(len(a), len(b)) >= 3 and (a in b or b in a)


def _match(items: list[Subscription], charged: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Pair subscriptions with recurring payments by name: exact names first, then one name
    inside the other. Each payment is used once."""
    keys = [_key(item.name) for item in items]
    free = {index: _key(payment["name"]) for index, payment in enumerate(charged)}
    pairs: dict[int, dict[str, Any]] = {}
    for test in (lambda a, b: a == b, _same):
        for number, key in enumerate(keys):
            if number in pairs:
                continue
            hit = next((i for i, other in free.items() if key and test(key, other)), None)
            if hit is not None:
                pairs[number] = charged[hit]
                del free[hit]
    return pairs


def _status(
    item: Subscription, payment: dict[str, Any] | None, history: bool, currency: str
) -> Status:
    """Only prices in the household's currency are compared with the bank."""
    if item.unit == "once":
        return "once"
    if not item.active:
        return "still_charged" if payment else "cancelled"
    if payment:
        if item.currency != currency:
            return "charged"
        gap = abs(payment["latest_cents"] - item.price_cents)
        limit = max(PRICE_TOLERANCE_MIN_CENTS, item.price_cents * PRICE_TOLERANCE)
        return "price_differs" if gap >= limit else "charged"
    # Recurring payments are found month by month, so a longer cycle is not expected to show.
    if PAYMENTS_A_YEAR[item.unit] / item.every < 12:
        return "not_due"
    return "not_charged" if history else "unknown"


def report(session: Session, month: str | None) -> dict[str, Any]:
    month = month or analytics.default_month(session)
    source = fetch(session)
    currency = app_settings.currency(session)
    trend = analytics.report(session, month)
    charged: list[dict[str, Any]] = trend["recurring"]  # type: ignore[assignment]
    history = len(trend["months"]) >= HISTORY_MONTHS  # type: ignore[arg-type]
    pairs = _match(source.items, charged)
    first = dt.date.fromisoformat(f"{month}-01")
    last = dt.date.fromisoformat(f"{analytics.shift(month, 1)}-01") - dt.timedelta(days=1)

    items = []
    for number, item in enumerate(source.items):
        payment = pairs.get(number)
        items.append(
            {
                "name": item.name,
                "price_cents": item.price_cents,
                "currency": item.currency,
                "every": item.every,
                "unit": item.unit,
                "next_payment": item.next_payment,
                "category": item.category,
                "active": item.active,
                "per_year_cents": per_year_cents(item),
                "status": _status(item, payment, history, currency),
                "charged_name": payment["name"] if payment else None,
                "charged_cents": payment["latest_cents"] if payment else None,
            }
        )
    renewals = [
        {
            "name": item.name,
            "date": when,
            "price_cents": item.price_cents,
            "currency": item.currency,
        }
        for item in source.items
        for when in payments_between(item, first, last)
    ]
    renewals.sort(key=lambda renewal: (renewal["date"], renewal["name"]))
    counted = [i for i in source.items if i.active and i.currency == currency and i.unit != "once"]
    used = {id(payment) for payment in pairs.values()}
    # Rent and bills repeat too, but are not subscriptions: only discretionary or uncategorised
    # payments are suggested as missing from the app.
    needs = set(session.scalars(select(Category.id).where(Category.non_discretionary.is_(True))))
    untracked = [p for p in charged if id(p) not in used and p["category_id"] not in needs]
    plugin = source.plugin
    return {
        "month": month,
        "source": {"id": plugin.id, "name": plugin.name, "adapter": plugin.adapter}
        if plugin
        else None,
        "error": source.error,
        "items": items,
        "untracked": [
            {key: payment[key] for key in ("name", "typical_cents", "category_id")}
            for payment in untracked
        ],
        "renewals": renewals,
        "renewals_cents": sum(r["price_cents"] for r in renewals if r["currency"] == currency),
        "per_year_cents": sum(per_year_cents(item) for item in counted),
        "other_currencies": sum(1 for i in source.items if i.active and i.currency != currency),
    }
