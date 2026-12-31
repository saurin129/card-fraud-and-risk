"""Plain sentences for each signal. Used until, and whenever, the AI explanation is missing."""

from typing import Any

from fraud_app.scoring.models import TipCheck


def _usd(value: float) -> str:
    return f"${value:,.2f}"


def _hour(hour: int) -> str:
    return f"{hour % 12 or 12} {'AM' if hour < 12 else 'PM'}"


def reason(code: str, e: dict[str, Any]) -> str:
    match code:
        case "F1":
            return (
                f"This purchase of {_usd(e['purchase_usd'])} is far above your usual "
                f"{_usd(e['usual_usd'])} for {e['compared_with'].replace('_', ' ')}."
            )
        case "F2" if "large_purchases" in e:
            count, minutes = e["large_purchases"], e["minutes"]
            return f"It is one of {count} large purchases within {minutes} minutes."
        case "F2":
            return f"It is one of {e['purchases']} purchases within {e['minutes']} minutes."
        case "F3":
            return (
                f"Your card was used in {e['from']} {e['minutes']} minutes earlier. "
                f"{e['to']} is {e['km']:,} km away, too far to travel in that time."
            )
        case "F4" if "new_country" in e:
            return "You have not used your card in this country before."
        case "F4":
            return f"{e['new_city']} is far from anywhere you have used your card before."
        case "F5" if e["entry_method"] == "keyed":
            return "The card number was typed in instead of using the card itself."
        case "F5" if e["entry_method"] == "swipe":
            return "The card was swiped, but you normally use the chip or tap to pay."
        case "F5":
            return "This is your first online purchase."
        case "F6":
            return f"You rarely buy anything around {_hour(e['local_hour'])}."
        case "F7":
            return (
                f"This is a new shop for you, and {e['category'].replace('_', ' ')} "
                "purchases are often a target for fraud."
            )
        case "F8":
            return (
                f"A tiny purchase of {_usd(e['small_purchase_usd'])} at a new online shop came "
                "first. Thieves often test a card that way."
            )
        case "F9":
            return f"You have not paid in {e['currency']} before."
        case "F10":
            return f"The same shop charged the same amount within {e['minutes']} minutes."
        case "F11":
            return f"The tip is {e['tip_percent']:g}% of the purchase, which looks like a mistake."
    raise ValueError(f"No sentence for signal {code}")


def tip_sentence(tip: TipCheck) -> str | None:
    """What to tell someone about their tip. None when there is nothing to say."""
    match tip.outcome:
        case "likely_mistake":
            return (
                f"The tip is {tip.percent:g}% and looks like a mistake. "
                f"The usual tip is about {tip.usual_percent:g}%."
            )
        case "already_included":
            return f"The bill already has a service charge, and the tip adds {tip.percent:g}%."
        case "higher_than_usual":
            return f"The tip is {tip.percent:g}%, above the usual {tip.usual_percent:g}%."
    return None
