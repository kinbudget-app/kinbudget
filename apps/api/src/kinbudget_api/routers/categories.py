"""Categories: two levels, a group and the categories inside it."""

from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from kinbudget_api.db import Db
from kinbudget_api.models import Category, CustomUtility, Rule, Transaction
from kinbudget_api.routers.common import found
from kinbudget_api.schemas import CategoryIn, CategoryOut

router = APIRouter(prefix="/api/categories", tags=["categories"])


def _children(session: Session, category_id: int) -> list[Category]:
    return list(session.scalars(select(Category).where(Category.parent_id == category_id)))


def _check_parent(session: Session, body: CategoryIn, own_id: int | None = None) -> None:
    """Refuse anything that would make a third level, or make a category its own parent."""
    if body.parent_id is None:
        return
    parent = found(session, Category, body.parent_id)
    has_children = own_id is not None and bool(_children(session, own_id))
    if parent.parent_id is not None or parent.id == own_id or has_children:
        raise HTTPException(422, "Categories have two levels only.")


def _values(session: Session, body: CategoryIn) -> dict[str, Any]:
    """The fields to store. A category inside a group is income exactly when the group is."""
    values = body.model_dump()
    if body.parent_id is not None:
        values["is_income"] = found(session, Category, body.parent_id).is_income
    return values


@router.get("")
def categories(session: Db) -> list[CategoryOut]:
    rows = session.scalars(select(Category).order_by(Category.id))
    return [CategoryOut.model_validate(row) for row in rows]


@router.post("", status_code=201)
def create_category(body: CategoryIn, session: Db) -> CategoryOut:
    _check_parent(session, body)
    category = Category(**_values(session, body))
    session.add(category)
    session.flush()
    return CategoryOut.model_validate(category)


@router.put("/{category_id}")
def update_category(category_id: int, body: CategoryIn, session: Db) -> CategoryOut:
    category = found(session, Category, category_id)
    _check_parent(session, body, category_id)
    for name, value in _values(session, body).items():
        setattr(category, name, value)
    for child in _children(session, category_id):
        child.is_income = category.is_income
    return CategoryOut.model_validate(category)


@router.delete("/{category_id}", status_code=204)
def delete_category(category_id: int, session: Db) -> None:
    """Only a category that nothing uses: no transactions, rules, utilities or categories in it."""
    category = found(session, Category, category_id)
    in_use = (
        session.scalar(
            select(Transaction.id).where(Transaction.category_id == category_id).limit(1)
        )
        or session.scalar(select(Rule.id).where(Rule.category_id == category_id).limit(1))
        or session.scalar(
            select(CustomUtility.id).where(CustomUtility.category_id == category_id).limit(1)
        )
        or _children(session, category_id)
    )
    if in_use:
        raise HTTPException(409, "This category is in use, so it cannot be deleted.")
    session.delete(category)
