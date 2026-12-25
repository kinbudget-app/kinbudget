"""Starting data. Safe to run again: each part is added only when its table is empty."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from kinbudget_api.models import (
    Account,
    AccountType,
    Category,
    Kind,
    MatchType,
    Merchant,
    PaymentMethod,
    Rule,
)

# name -> (non_discretionary, subcategories)
CATEGORIES: dict[str, tuple[bool, list[str]]] = {
    "Groceries": (True, ["Supermarket", "Butcher and market", "Bakery"]),
    "Eating out": (False, ["Restaurants", "Delivery", "Coffee and snacks"]),
    "Home": (True, ["Rent or mortgage", "Condominium", "Furniture and home goods", "Repairs"]),
    "Utilities": (True, ["Electricity", "Water", "Gas", "Water heating", "Internet and phone"]),
    "Health": (True, ["Pharmacy", "Doctors and hospitals", "Insurance"]),
    "Transport": (True, ["Fuel", "Parking and tolls", "Public transport", "Taxi and ride apps"]),
    "Children": (True, ["School and nursery", "Activities", "Children's clothes and toys"]),
    "Shopping": (False, ["Clothes and shoes", "Electronics", "Online shopping"]),
    "Leisure": (False, ["Sport", "Subscriptions", "Travel", "Culture"]),
    "Fees and taxes": (True, ["Bank fees", "Taxes"]),
    "Income": (False, ["Salary", "Benefits and refunds", "Other income"]),
    "Other": (False, []),
}

_STARTS, _CONTAINS = MatchType.STARTS_WITH, MatchType.CONTAINS

# match type, pattern, payment method, category
RULES: list[tuple[MatchType, str, PaymentMethod | None, str | None]] = [
    (_STARTS, "SEPADD", PaymentMethod.DIRECT_DEBIT, None),
    (_STARTS, "Trf p/", PaymentMethod.BANK_TRANSFER, None),
    (_STARTS, "SEPA de", PaymentMethod.BANK_TRANSFER, None),
    (_STARTS, "Transferencia", PaymentMethod.BANK_TRANSFER, None),
    (_STARTS, "Com. ", None, "Bank fees"),
    (_STARTS, "Imposto selo", None, "Bank fees"),
    (_STARTS, "Imposto do selo", None, "Bank fees"),
    # Common chains in Portugal.
    (_CONTAINS, "CONTINENTE", None, "Supermarket"),
    (_CONTAINS, "PINGO DOCE", None, "Supermarket"),
    (_CONTAINS, "LIDL", None, "Supermarket"),
    (_CONTAINS, "AUCHAN", None, "Supermarket"),
    (_CONTAINS, "MERCADONA", None, "Supermarket"),
    (_CONTAINS, "SUPERCOR", None, "Supermarket"),
    (_CONTAINS, "MINIPRECO", None, "Supermarket"),
    (_CONTAINS, "UBER * EATS", None, "Delivery"),
    (_CONTAINS, "GLOVO", None, "Delivery"),
    (_CONTAINS, "BOLT.EU", None, "Taxi and ride apps"),
    (_CONTAINS, "MCDONALDS", None, "Restaurants"),
    (_CONTAINS, "FARMACIA", None, "Pharmacy"),
    (_CONTAINS, "HOSPITAL", None, "Doctors and hospitals"),
    (_CONTAINS, "GALP", None, "Fuel"),
    (_CONTAINS, "REPSOL", None, "Fuel"),
    (_CONTAINS, "EASYPARK", None, "Parking and tolls"),
    (_CONTAINS, "VIA VERDE", None, "Parking and tolls"),
    (_CONTAINS, "EDP COMERCIAL", None, "Electricity"),
    (_CONTAINS, "IKEA", None, "Furniture and home goods"),
    (_CONTAINS, "WORTEN", None, "Electronics"),
]

# Household providers: text to look for -> (category, name shown).
# Gas for the home is billed as PETROGAL. GALP on its own is car fuel.
PROVIDERS: dict[str, tuple[str, str]] = {
    "ENDESA": ("Electricity", "Endesa"),
    "EPAL": ("Water", "EPAL"),
    "PETROGAL": ("Gas", "Petrogal"),
    "VERDAI": ("Water heating", "Verdai"),
    "VODAFONE": ("Internet and phone", "Vodafone"),
    "DIGI": ("Internet and phone", "Digi"),
    "AMIGO": ("Internet and phone", "Amigo"),
}


def seed(session: Session) -> None:
    if not session.scalar(select(Account.id).limit(1)):
        session.add_all(
            [
                Account(type=AccountType.BANK, name="Atlântico Europa", opening_cents=0),
                Account(type=AccountType.CASH, name="Cash", opening_cents=0),
            ]
        )
    if not session.scalar(select(Category.id).limit(1)):
        for name, (non_discretionary, children) in CATEGORIES.items():
            income = name == "Income"
            parent = Category(name=name, non_discretionary=non_discretionary, is_income=income)
            session.add(parent)
            session.add_all(
                Category(
                    name=c, non_discretionary=non_discretionary, is_income=income, parent=parent
                )
                for c in children
            )
    session.flush()
    if not session.scalar(select(Rule.id).limit(1)):
        by_name = {category.name: category for category in session.scalars(select(Category))}
        session.add_all(
            Rule(
                priority=200,  # after the user's own rules
                match_type=match_type,
                pattern=pattern,
                payment_method=method,
                category=by_name[category] if category else None,
            )
            for match_type, pattern, method, category in RULES
        )
        session.add_all(
            Rule(
                priority=200,
                match_type=_CONTAINS,
                pattern=pattern,
                category=by_name[category],
                merchant=Merchant(name=name),
            )
            for pattern, (category, name) in PROVIDERS.items()
        )
        session.add(
            Rule(
                priority=200,
                match_type=_STARTS,
                pattern="Levantamento",
                kind=Kind.TRANSFER,
                payment_method=PaymentMethod.ATM,
            )
        )
    session.flush()
