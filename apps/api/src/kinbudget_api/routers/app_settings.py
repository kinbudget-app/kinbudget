"""Household-wide settings: how often the mailbox is checked, and the currency."""

from fastapi import APIRouter

from kinbudget_api.db import Db
from kinbudget_api.money import CURRENCIES, LOCALES
from kinbudget_api.schemas import MoneySettings, MoneySettingsOut, SyncSettings, SyncSettingsOut
from kinbudget_api.services import app_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _out(session: Db) -> SyncSettingsOut:
    return SyncSettingsOut(
        interval_minutes=app_settings.sync_interval(session),
        default_minutes=app_settings.default_interval(),
        minimum=app_settings.MIN_INTERVAL,
        maximum=app_settings.MAX_INTERVAL,
    )


@router.get("/sync")
def get_sync(session: Db) -> SyncSettingsOut:
    return _out(session)


@router.put("/sync")
def put_sync(body: SyncSettings, session: Db) -> SyncSettingsOut:
    app_settings.set_sync_interval(session, body.interval_minutes)
    return _out(session)


def _money(session: Db) -> MoneySettingsOut:
    return MoneySettingsOut(
        currency=app_settings.currency(session),
        number_locale=app_settings.number_locale(session),
        currencies=list(CURRENCIES),
        number_locales=list(LOCALES),
        has_transactions=app_settings.has_transactions(session),
    )


@router.get("/money")
def get_money(session: Db) -> MoneySettingsOut:
    return _money(session)


@router.put("/money")
def put_money(body: MoneySettings, session: Db) -> MoneySettingsOut:
    app_settings.set_money(session, body.currency, body.number_locale)
    return _money(session)
