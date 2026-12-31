"""Turn typed or uploaded text into a Transaction, with messages a person can act on."""

import re
import unicodedata
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from fraud_app.scoring.models import CATEGORIES, ENTRY_METHODS, IN_PERSON, Transaction
from fraud_app.scoring.money import CURRENCIES
from fraud_app.scoring.places import all_places, find_place

MAX_AMOUNT = 1_000_000_000_000  # minor units
_CARD_LIKE = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
_COUNTRIES = {country for country, _ in all_places()}


class BadInput(ValueError):
    """The message is safe to show to the person."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


def looks_like_card_number(text: str) -> bool:
    for match in _CARD_LIKE.finditer(text):
        digits = [int(c) for c in reversed(match.group()) if c.isdigit()]
        total = sum(digits[0::2]) + sum(sum(divmod(2 * d, 10)) for d in digits[1::2])
        if total % 10 == 0 and any(digits):
            return True
    return False


def parse_amount(field: str, text: str, currency: str) -> int:
    places = CURRENCIES[currency][0]
    # Plain digits only: no exponents, signs, thousands separators or non-Latin digits.
    if not re.fullmatch(r"[0-9]{1,13}(\.[0-9]+)?", text):
        raise BadInput(field, "Use a plain number, such as 1250.50.")
    try:
        minor = Decimal(text).scaleb(places)
    except InvalidOperation as error:
        raise BadInput(field, "Use a plain number, such as 1250.50.") from error
    if minor != minor.to_integral_value():
        raise BadInput(field, f"{currency} amounts have at most {places} decimal places.")
    if minor > MAX_AMOUNT:
        raise BadInput(field, "This amount is too large.")
    return int(minor)


def _choice(field: str, value: str, allowed) -> str:
    if value not in allowed:
        raise BadInput(field, f"'{value[:40]}' is not one of the allowed values.")
    return value


def parse_charge(
    *,
    transaction_time: str,
    merchant_name: str,
    merchant_category: str,
    purchase_amount: str,
    tip_amount: str,
    service_charge_included: bool,
    currency: str,
    country: str,
    city: str,
    entry_method: str,
) -> Transaction:
    try:
        occurred_at = datetime.fromisoformat(transaction_time)
        offset = occurred_at.utcoffset()
        too_late = offset is not None and occurred_at > datetime.now(UTC) + timedelta(days=1)
    except (ValueError, OverflowError) as error:
        message = "Use a date and time such as 2026-11-03T18:42:00-06:00."
        raise BadInput("transaction_time", message) from error
    if offset is None:
        raise BadInput("transaction_time", "Add the time zone offset, such as -06:00.")
    if offset.total_seconds() % 60 or occurred_at.year < 2000 or too_late:
        raise BadInput("transaction_time", "This date is out of range.")

    name = " ".join(merchant_name.split())
    if not 1 <= len(name) <= 100 or any(unicodedata.category(c)[0] == "C" for c in name):
        raise BadInput("merchant_name", "Enter a merchant name of up to 100 characters.")
    if looks_like_card_number(name):
        raise BadInput("merchant_name", "This looks like a card number. Never enter one here.")

    _choice("currency", currency, CURRENCIES)
    purchase = parse_amount("purchase_amount", purchase_amount, currency)
    if purchase == 0:
        raise BadInput("purchase_amount", "The purchase must be more than zero.")
    _choice("merchant_category", merchant_category, CATEGORIES)
    _choice("entry_method", entry_method, ENTRY_METHODS)
    _choice("country", country, _COUNTRIES)

    place = None
    if city:
        try:
            place = find_place(country, city)
        except KeyError as error:
            raise BadInput("city", f"'{city[:40]}' is not in the city list.") from error
    elif entry_method in IN_PERSON:
        raise BadInput("city", "Choose a city for a purchase made in person.")

    return Transaction(
        occurred_at=occurred_at,
        merchant_name=name,
        merchant_category=merchant_category,
        purchase_minor=purchase,
        tip_minor=parse_amount("tip_amount", tip_amount or "0", currency),
        service_charge_included=service_charge_included,
        currency=currency,
        country=country,
        city=place.city if place else None,
        lat=place.lat if place else None,
        lon=place.lon if place else None,
        entry_method=entry_method,
    )
