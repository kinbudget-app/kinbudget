"""The envelope budget and the month-by-month analytics. Both are worked out from the ledger."""

from fastapi import APIRouter, HTTPException

from kinbudget_api.db import Db
from kinbudget_api.models import Category
from kinbudget_api.routers.common import MonthPath, MonthQuery, found
from kinbudget_api.schemas import AllocationIn, Analytics, Copied, EnvelopeReport
from kinbudget_api.services import analytics, envelopes

router = APIRouter(prefix="/api", tags=["budget"])


@router.get("/envelopes")
def envelope_report(session: Db, month: MonthQuery = None) -> EnvelopeReport:
    """Every envelope for one month. Without a month, the newest month with a statement."""
    chosen = month or analytics.default_month(session)
    return EnvelopeReport.model_validate(envelopes.report(session, chosen))


@router.put("/envelopes/{month}/{category_id}", status_code=204)
def plan_envelope(month: MonthPath, category_id: int, body: AllocationIn, session: Db) -> None:
    """Set the money planned for one envelope. Zero removes the plan."""
    if found(session, Category, category_id).is_income:
        raise HTTPException(422, "Money is not planned for income categories.")
    envelopes.set_allocation(session, category_id, month, body.amount_cents)


@router.post("/envelopes/{month}/copy-previous")
def copy_previous_plan(month: MonthPath, session: Db) -> Copied:
    """Fill this month's empty envelopes with what was planned for them last month."""
    return Copied(count=envelopes.copy_previous(session, month))


@router.post("/envelopes/{month}/fill-from-history")
def fill_from_history(month: MonthPath, session: Db) -> Copied:
    """Plan this month's empty envelopes at what they cost on average in the last three months."""
    return Copied(count=envelopes.fill_from_history(session, month))


@router.get("/analytics")
def analytics_report(session: Db, month: MonthQuery = None) -> Analytics:
    return Analytics.model_validate(analytics.report(session, month))
