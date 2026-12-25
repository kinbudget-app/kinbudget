"""The API, one router per feature.

To add a feature, write its router and list it here. To remove one, delete it from this list.
Every router in PROTECTED needs a signed-in user; `auth` is the only one that does not.
"""

from fastapi import APIRouter

from kinbudget_api.routers import (
    accounts,
    app_settings,
    auth,
    budget,
    categories,
    custom_utilities,
    plugins,
    rules,
    statements,
    subscriptions,
    transactions,
    users,
    utilities,
)

PUBLIC: list[APIRouter] = [auth.router]

PROTECTED: list[APIRouter] = [
    accounts.router,
    categories.router,
    transactions.router,
    rules.router,
    budget.router,
    statements.router,
    utilities.router,
    custom_utilities.router,
    app_settings.router,
    plugins.router,
    subscriptions.router,
    users.router,
]
