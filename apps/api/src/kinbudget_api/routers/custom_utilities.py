"""Utilities the household adds to the Utilities page, next to the built-in ones."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from kinbudget_api.db import Db
from kinbudget_api.models import CustomUtility, UtilityBill
from kinbudget_api.routers.common import found, tidy_name
from kinbudget_api.schemas import CustomUtilityIn, CustomUtilityOut
from kinbudget_api.services import utilities

router = APIRouter(prefix="/api/utilities", tags=["utilities"])


def _out(custom: CustomUtility, counts: dict[int, int]) -> CustomUtilityOut:
    return CustomUtilityOut(
        id=custom.id,
        name=custom.name,
        category_id=custom.category_id,
        unit=custom.unit,
        bills=counts.get(custom.id, 0),
    )


@router.get("")
def listed(session: Db) -> list[CustomUtilityOut]:
    counts = utilities.bill_counts(session)
    rows = session.scalars(select(CustomUtility).order_by(CustomUtility.name, CustomUtility.id))
    return [_out(custom, counts) for custom in rows]


@router.post("", status_code=201)
def create(body: CustomUtilityIn, session: Db) -> CustomUtilityOut:
    custom = CustomUtility(name=tidy_name(body.name), unit=body.unit, category_id=body.category_id)
    # Checked before a new category is made, so a clash leaves nothing behind.
    utilities.check_custom_utility(session, custom)
    custom.category_id = utilities.spending_category(session, body.category_id, custom.name).id
    utilities.check_custom_utility(session, custom)
    session.add(custom)
    session.flush()
    return _out(custom, {})


@router.put("/{utility_id}")
def update(utility_id: int, body: CustomUtilityIn, session: Db) -> CustomUtilityOut:
    custom = found(session, CustomUtility, utility_id)
    if body.category_id is None:
        raise HTTPException(422, "Choose the category this utility shows.")
    with session.no_autoflush:
        custom.name = tidy_name(body.name)
        custom.category_id = utilities.spending_category(session, body.category_id, custom.name).id
        custom.unit = body.unit
        utilities.check_custom_utility(session, custom)
    session.flush()
    return _out(custom, utilities.bill_counts(session))


@router.delete("/{utility_id}", status_code=204)
def delete(utility_id: int, session: Db) -> None:
    """Its category and the payments in it stay. Bills must be deleted first."""
    custom = found(session, CustomUtility, utility_id)
    if session.scalar(
        select(UtilityBill.id).where(UtilityBill.custom_utility_id == utility_id).limit(1)
    ):
        raise HTTPException(409, "Delete this utility's bills first.")
    session.delete(custom)
