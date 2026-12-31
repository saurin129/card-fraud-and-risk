"""Amounts are whole minor units (cents, yen) plus a currency code."""

from decimal import ROUND_HALF_UP, Decimal

# Currency: (decimal places, US dollars for one unit). Fixed demo rates, not live ones.
CURRENCIES: dict[str, tuple[int, Decimal]] = {
    "USD": (2, Decimal("1")),
    "AUD": (2, Decimal("0.66")),
    "BRL": (2, Decimal("0.18")),
    "CAD": (2, Decimal("0.72")),
    "CHF": (2, Decimal("1.20")),
    "EUR": (2, Decimal("1.15")),
    "GBP": (2, Decimal("1.32")),
    "INR": (2, Decimal("0.0115")),
    "JPY": (0, Decimal("0.0067")),
    "KRW": (0, Decimal("0.00072")),
    "KWD": (3, Decimal("3.25")),
    "MXN": (2, Decimal("0.054")),
    "SGD": (2, Decimal("0.77")),
}


def to_usd(minor: int, currency: str) -> Decimal:
    places, rate = CURRENCIES[currency]
    amount = Decimal(minor).scaleb(-places) * rate
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def from_usd(usd: float, currency: str) -> int:
    places, rate = CURRENCIES[currency]
    amount = (Decimal(str(usd)) / rate).scaleb(places)
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
