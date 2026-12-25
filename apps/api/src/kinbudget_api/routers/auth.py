"""Signing in and out, and changing your own password. Every other router needs a session."""

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response

from kinbudget_api.config import get_settings
from kinbudget_api.db import Db
from kinbudget_api.models import User
from kinbudget_api.schemas import Login, PasswordChange, UserOut
from kinbudget_api.services import auth

router = APIRouter(prefix="/api/auth", tags=["auth"])
limiter = auth.LoginLimiter()

COOKIE = "kinbudget_session"
Token = Annotated[str | None, Cookie(alias=COOKIE)]


def current_user(session: Db, token: Token = None) -> User:
    """The signed-in user, or 401. Used as a dependency by every protected router."""
    user = auth.session_user(session, token) if token else None
    if user is None:
        raise HTTPException(401, "Please sign in.")
    return user


def _address(request: Request) -> str:
    """Where a password attempt came from, refused if it has failed too often lately."""
    address = request.client.host if request.client else "unknown"
    if limiter.blocked(address):
        raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")
    return address


@router.post("/login")
def login(body: Login, request: Request, response: Response, session: Db) -> UserOut:
    address = _address(request)
    user = auth.check_password(session, body.username.strip(), body.password)
    if user is None:
        limiter.failed(address)
        raise HTTPException(401, "Wrong username or password.")
    limiter.succeeded(address)
    settings = get_settings()
    response.set_cookie(
        COOKIE,
        auth.start_session(session, user, settings.session_days),
        max_age=settings.session_days * 86_400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )
    return UserOut.model_validate(user)


@router.post("/logout", status_code=204)
def logout(response: Response, session: Db, token: Token = None) -> None:
    if token:
        auth.end_session(session, token)
    response.delete_cookie(COOKIE)


@router.get("/me")
def me(user: Annotated[User, Depends(current_user)]) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/password", status_code=204)
def change_password(
    body: PasswordChange,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    session: Db,
    token: Token = None,
) -> None:
    """Asks for the current password. Every other session of this user is signed out."""
    address = _address(request)
    if auth.check_password(session, user.username, body.current) is None:
        limiter.failed(address)
        raise HTTPException(400, "The current password is not right.")
    limiter.succeeded(address)
    auth.change_password(session, user, body.new, token)
