"""Passwords (argon2), login sessions, household members and the login rate limit."""

import hashlib
import secrets
import time
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from kinbudget_api.models import LoginSession, User

_hasher = PasswordHasher()
# Checked when the username is unknown, so both failures take the same time.
_DUMMY_HASH = _hasher.hash(secrets.token_hex())


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def find_user(session: Session, username: str) -> User | None:
    return session.scalar(select(User).where(func.lower(User.username) == username.strip().lower()))


def check_password(session: Session, username: str, password: str) -> User | None:
    user = find_user(session, username)
    try:
        _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return None
    return user


def start_session(session: Session, user: User, days: int) -> str:
    now = datetime.now(UTC)
    session.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
    token = secrets.token_urlsafe(32)
    session.add(
        LoginSession(
            token_hash=_token_hash(token), user_id=user.id, expires_at=now + timedelta(days=days)
        )
    )
    return token


def session_user(session: Session, token: str) -> User | None:
    return session.scalar(
        select(User)
        .join(LoginSession, LoginSession.user_id == User.id)
        .where(
            LoginSession.token_hash == _token_hash(token),
            LoginSession.expires_at > datetime.now(UTC),
        )
    )


def end_session(session: Session, token: str) -> None:
    session.execute(delete(LoginSession).where(LoginSession.token_hash == _token_hash(token)))


class MemberError(Exception):
    """The change to the household's members is not allowed."""


def add_member(session: Session, username: str, password: str) -> User:
    username = username.strip()
    if find_user(session, username):
        raise MemberError("Someone with this username is already in the household.")
    user = User(username=username, password_hash=hash_password(password))
    session.add(user)
    session.flush()
    return user


def remove_member(session: Session, user: User, by: User) -> None:
    if user.id == by.id:
        raise MemberError("You cannot remove yourself. Ask someone else in the household to.")
    session.delete(user)  # their sessions go with them
    session.flush()


def reset_password(session: Session, user: User, new: str) -> None:
    """Sets another member's password and signs them out everywhere."""
    change_password(session, user, new, keep_token=None)


def change_password(session: Session, user: User, new: str, keep_token: str | None) -> None:
    """Sets the password and ends every other session, so a lost device is signed out."""
    user.password_hash = hash_password(new)
    keep = _token_hash(keep_token) if keep_token else ""
    session.execute(
        delete(LoginSession).where(LoginSession.user_id == user.id, LoginSession.token_hash != keep)
    )


class LoginLimiter:
    """Blocks an address after too many failed logins. In memory, as there is one API process."""

    def __init__(self, limit: int = 10, window_seconds: int = 900) -> None:
        self.limit, self.window = limit, window_seconds
        self._failures: dict[str, list[float]] = defaultdict(list)

    def blocked(self, address: str) -> bool:
        recent = [t for t in self._failures.get(address, []) if t > time.monotonic() - self.window]
        if recent:
            self._failures[address] = recent
        else:
            self._failures.pop(address, None)
        return len(recent) >= self.limit

    def failed(self, address: str) -> None:
        self._failures[address].append(time.monotonic())

    def succeeded(self, address: str) -> None:
        self._failures.pop(address, None)
