"""Bank accounts, credit cards and the one cash account."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from kinbudget_api.db import Db
from kinbudget_api.models import Account, AccountType, StatementImport, Transaction
from kinbudget_api.routers.common import found, tidy_name
from kinbudget_api.schemas import AccountIn, AccountOut, AccountUpdate
from kinbudget_api.services import ledger

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


def account_out(session: Session, item: Account) -> AccountOut:
    """The account with its balance split into a starting point and the movements since."""
    base, movements = ledger.balance_parts(session, item)
    return AccountOut(
        id=item.id,
        type=item.type,
        name=item.name,
        opening_cents=item.opening_cents,
        balance_cents=None if base is None else base + movements,
        base_cents=base,
        movements_cents=movements,
    )


def _unique_name(session: Session, name: str, own_id: int | None = None) -> str:
    """The tidied name, refused if another account already uses it (case is ignored)."""
    name = tidy_name(name)
    clash = select(Account.id).where(func.lower(Account.name) == name.lower())
    if own_id is not None:
        clash = clash.where(Account.id != own_id)
    if session.scalar(clash):
        raise HTTPException(409, "An account with this name already exists.")
    return name


@router.get("")
def accounts(session: Db) -> list[AccountOut]:
    return [account_out(session, a) for a in session.scalars(select(Account).order_by(Account.id))]


@router.post("", status_code=201)
def create_account(body: AccountIn, session: Db) -> AccountOut:
    """A new bank account or credit card. There is only ever one cash account."""
    item = Account(type=body.type, name=_unique_name(session, body.name), opening_cents=0)
    session.add(item)
    session.flush()
    return account_out(session, item)


@router.patch("/cash")
def update_cash(body: AccountUpdate, session: Db) -> AccountOut:
    """The cash the household had before the first statement or withdrawal."""
    cash = ledger.account(session, AccountType.CASH)
    cash.opening_cents = body.opening_cents
    return account_out(session, cash)


@router.put("/{account_id}")
def rename_account(account_id: int, body: AccountIn, session: Db) -> AccountOut:
    """Only the name changes. The type is fixed once statements may belong to the account."""
    item = found(session, Account, account_id)
    item.name = _unique_name(session, body.name, own_id=item.id)
    return account_out(session, item)


@router.delete("/{account_id}", status_code=204)
def delete_account(account_id: int, session: Db) -> None:
    """Only an unused account goes. Cash and the last bank account always stay."""
    item = found(session, Account, account_id)
    if item.type is AccountType.CASH:
        raise HTTPException(409, "The cash account cannot be deleted.")
    if item.type is AccountType.BANK and len(ledger.bank_ids(session)) < 2:
        raise HTTPException(409, "There must be at least one bank account.")
    in_use = session.scalar(
        select(Transaction.id).where(Transaction.account_id == item.id).limit(1)
    ) or session.scalar(
        select(StatementImport.id).where(StatementImport.account_id == item.id).limit(1)
    )
    if in_use:
        raise HTTPException(409, "This account has transactions or statements, so it is kept.")
    session.delete(item)
