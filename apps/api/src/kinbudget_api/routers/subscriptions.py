"""Subscriptions: the list from the subscriptions plugin in use, set against the bank."""

from fastapi import APIRouter

from kinbudget_api.db import Db
from kinbudget_api.routers.common import MonthQuery
from kinbudget_api.schemas import SubscriptionReport
from kinbudget_api.services import subscriptions

router = APIRouter(prefix="/api/subscriptions", tags=["subscriptions"])


@router.get("")
def subscription_report(session: Db, month: MonthQuery = None) -> SubscriptionReport:
    """Every subscription with what the bank charged, renewals in the month, and payments the
    bank repeats that are not listed. Without a plugin in use, `source` is null."""
    return SubscriptionReport.model_validate(subscriptions.report(session, month))
