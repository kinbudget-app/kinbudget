"""Settings changed in the app. Without a saved value, the deployment's default applies."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from kinbudget_api.config import get_settings
from kinbudget_api.models import AppSettings, Transaction
from kinbudget_api.money import DEFAULT_CURRENCY, DEFAULT_LOCALE

MIN_INTERVAL = 5
MAX_INTERVAL = 24 * 60


def default_interval() -> int:
    minutes = round(get_settings().sync_interval_hours * 60)
    return min(max(minutes, MIN_INTERVAL), MAX_INTERVAL)


def sync_interval(session: Session) -> int:
    """Minutes between email checks."""
    row = session.get(AppSettings, 1)
    return row.sync_interval_minutes if row and row.sync_interval_minutes else default_interval()


def _row(session: Session) -> AppSettings:
    row = session.get(AppSettings, 1)
    if row is None:
        row = AppSettings(id=1)
        session.add(row)
    return row


def set_sync_interval(session: Session, minutes: int) -> None:
    _row(session).sync_interval_minutes = minutes
    session.flush()


def currency(session: Session) -> str:
    row = session.get(AppSettings, 1)
    return row.currency if row and row.currency else DEFAULT_CURRENCY


def number_locale(session: Session) -> str:
    row = session.get(AppSettings, 1)
    return row.number_locale if row and row.number_locale else DEFAULT_LOCALE


def set_money(session: Session, code: str, locale: str) -> None:
    row = _row(session)
    row.currency, row.number_locale = code, locale
    session.flush()


def has_transactions(session: Session) -> bool:
    return session.scalar(select(Transaction.id).limit(1)) is not None
