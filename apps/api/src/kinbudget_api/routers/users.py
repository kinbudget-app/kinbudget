"""The people in the household. Everyone sees the same accounts and transactions."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from kinbudget_api.db import Db
from kinbudget_api.models import LoginSession, User
from kinbudget_api.routers.auth import current_user
from kinbudget_api.routers.common import found
from kinbudget_api.schemas import MemberIn, MemberOut, MemberPassword
from kinbudget_api.services import auth

router = APIRouter(prefix="/api", tags=["users"])
Me = Annotated[User, Depends(current_user)]


def _out(session: Session, user: User) -> MemberOut:
    """The member, and whether they are signed in anywhere right now."""
    live = session.scalar(
        select(LoginSession.token_hash)
        .where(LoginSession.user_id == user.id, LoginSession.expires_at > datetime.now(UTC))
        .limit(1)
    )
    return MemberOut(
        id=user.id, username=user.username, created_at=user.created_at, signed_in=live is not None
    )


@router.get("/users")
def members(session: Db) -> list[MemberOut]:
    return [
        _out(session, u) for u in session.scalars(select(User).order_by(User.created_at, User.id))
    ]


@router.post("/users", status_code=201)
def add_member(body: MemberIn, session: Db) -> MemberOut:
    try:
        return _out(session, auth.add_member(session, body.username, body.password))
    except auth.MemberError as error:
        raise HTTPException(409, str(error)) from error


@router.delete("/users/{user_id}", status_code=204)
def remove_member(user_id: int, me: Me, session: Db) -> None:
    try:
        auth.remove_member(session, found(session, User, user_id), me)
    except auth.MemberError as error:
        raise HTTPException(409, str(error)) from error


@router.post("/users/{user_id}/password", status_code=204)
def reset_password(user_id: int, body: MemberPassword, me: Me, session: Db) -> None:
    """Another member's password. To change your own, give the current one (see /auth/password)."""
    if user_id == me.id:
        raise HTTPException(409, "Change your own password with your current one.")
    auth.reset_password(session, found(session, User, user_id), body.new)
