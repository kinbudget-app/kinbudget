"""Adapters for subscriptions plugins: one per app, all returning the same `Subscription`."""

from kinbudget_api.models import Adapter
from kinbudget_api.subscriptions.base import SourceError, Subscription, SubscriptionAdapter
from kinbudget_api.subscriptions.json_list import JsonAdapter
from kinbudget_api.subscriptions.wallos import WallosAdapter

ADAPTERS: dict[Adapter, SubscriptionAdapter] = {
    Adapter.WALLOS: WallosAdapter(),
    Adapter.JSON: JsonAdapter(),
}

__all__ = ["ADAPTERS", "SourceError", "Subscription", "SubscriptionAdapter"]
