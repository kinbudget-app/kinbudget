"""The household's currency and number format.

Amounts are whole cents of one currency, so only currencies with two decimal places are offered.
Changing the currency relabels the amounts; it never converts them.
"""

DEFAULT_CURRENCY = "EUR"
DEFAULT_LOCALE = "en-IE"

# Code -> the signs a bank file may write next to an amount, besides the code itself.
CURRENCIES: dict[str, tuple[str, ...]] = {
    "EUR": ("€",),
    "USD": ("$", "US$"),
    "GBP": ("£",),
    "CHF": ("Fr.", "Fr"),
    "PLN": ("zł",),
    "SEK": ("kr",),
    "NOK": ("kr",),
    "DKK": ("kr",),
    "CZK": ("Kč",),
    "HUF": ("Ft",),
    "RON": ("lei",),
    "CAD": ("$", "CA$", "C$"),
    "AUD": ("$", "A$", "AU$"),
    "NZD": ("$", "NZ$"),
    "BRL": ("R$",),
}

# How numbers are written, by the locale that writes them that way.
LOCALES: dict[str, str] = {
    "en-IE": "1,234.56",
    "de-DE": "1.234,56",
    "fr-FR": "1 234,56",
    "de-CH": "1'234.56",
}


def currencies_written_as(sign: str) -> set[str]:
    """The currencies a sign or code next to an amount can stand for. Empty if unknown."""
    if sign.upper() in CURRENCIES:
        return {sign.upper()}
    return {code for code, signs in CURRENCIES.items() if sign in signs}
