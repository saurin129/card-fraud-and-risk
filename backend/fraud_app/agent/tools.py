"""What the investigator may look up. Read-only, and only about one cardholder.

Everything comes from a Context that was loaded for the person who made the charge, so there is
no user ID for the model to supply and nothing here can reach anyone else's data.
"""

from collections import Counter
from collections.abc import Callable
from datetime import timedelta
from statistics import median
from typing import Any

from fraud_app.scoring import rules
from fraud_app.scoring.fraud import large_from
from fraud_app.scoring.models import CATEGORIES, Context, Transaction

RECENT_ROWS = 20
TRIP_DAYS = 60


def _elapsed(gap: timedelta) -> str:
    minutes = round(gap.total_seconds() / 60)
    if minutes < 120:
        return f"{minutes} minutes"
    if minutes < 48 * 60:
        return f"{minutes / 60:.1f} hours"
    return f"{minutes // (24 * 60)} days"


def _brief(t: Transaction, charge: Transaction) -> dict[str, Any]:
    """The gap is given because a model may compare clock times from different time zones."""
    return {
        "local_time": t.occurred_at.isoformat(timespec="minutes"),
        "before_this_charge": _elapsed(charge.occurred_at - t.occurred_at),
        "merchant": t.merchant_name,
        "category": t.merchant_category,
        "total_usd": float(t.total_usd),
        "place": f"{t.city or 'online'}, {t.country}",
        "entry_method": t.entry_method,
    }


def _amounts(charges: list[Transaction]) -> dict[str, Any]:
    if not charges:
        return {"purchases": 0}
    amounts = [float(t.purchase_usd) for t in charges]
    return {
        "purchases": len(amounts),
        "usual_usd": round(median(amounts), 2),
        "largest_usd": max(amounts),
    }


class Tools:
    def __init__(self, charge: Transaction, context: Context) -> None:
        self.charge = charge
        self.context = context

    def get_spending_baseline(self, category: str) -> dict[str, Any]:
        history = self.context.history
        limit = large_from(history)
        return {
            "category": _amounts([t for t in history if t.merchant_category == category]),
            "all_categories": _amounts(list(history)),
            "large_purchase_from_usd": None if limit is None else round(limit, 2),
            "entry_methods": dict(Counter(t.entry_method for t in history)),
            "purchases_by_local_hour": dict(sorted(Counter(_hours(history)).items())),
        }

    def get_recent_transactions(self) -> dict[str, Any]:
        recent = self.context.recent
        older = [t for t in self.context.history if t not in recent]
        return {
            "last_24_hours_including_unconfirmed": [
                _brief(t, self.charge) for t in recent[-RECENT_ROWS:]
            ],
            "before_that": [_brief(t, self.charge) for t in older[-RECENT_ROWS:]],
        }

    def get_merchant_history(self) -> dict[str, Any]:
        same = [t for t in self.context.history if t.merchant_key == self.charge.merchant_key]
        return _amounts(same) | {"latest": [_brief(t, self.charge) for t in same[-5:]]}

    def get_location_history(self) -> dict[str, Any]:
        history = self.context.history
        places = Counter((t.country, t.city) for t in history if t.city)
        last = {(t.country, t.city): t.occurred_at for t in history}
        since = self.charge.occurred_at - timedelta(days=TRIP_DAYS)
        known = {*history, *self.context.recent}
        trips = sorted(
            (
                t
                for t in known
                if t.merchant_category in ("travel", "lodging") and t.occurred_at >= since
            ),
            key=lambda t: t.occurred_at,
        )
        return {
            "home_country": self.context.home.country,
            "places": [
                {
                    "place": f"{city}, {country}",
                    "purchases": count,
                    "last_seen": last[country, city].date().isoformat(),
                }
                for (country, city), count in places.most_common(20)
            ],
            f"travel_and_lodging_last_{TRIP_DAYS}_days": [
                _brief(t, self.charge) for t in trips[-10:]
            ],
        }

    def get_tip_history(self) -> dict[str, Any]:
        category = self.charge.merchant_category
        tips = [
            t.tip_percent
            for t in self.context.history
            if t.merchant_category == category and t.tip_minor
        ]
        return {
            "category": category,
            "past_tips": len(tips),
            "usual_percent": round(median(tips), 1) if tips else None,
            "highest_percent": round(max(tips), 1) if tips else None,
        }

    def get_prior_flags(self) -> dict[str, Any]:
        return {
            "days": rules.PRIOR_FLAG_DAYS,
            "flags_not_cleared_by_an_analyst": self.context.prior_flags,
        }

    def run(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Raises ValueError for anything that is not a listed tool with valid arguments."""
        if name not in NAMES:
            raise ValueError("There is no such tool.")
        if name == "get_spending_baseline":
            category = arguments.get("category")
            if set(arguments) != {"category"} or category not in CATEGORIES:
                raise ValueError("Give one category from the list.")
        elif arguments:
            raise ValueError("This tool takes no arguments.")
        tool: Callable[..., dict[str, Any]] = getattr(self, name)
        return tool(**arguments)


def _hours(history: tuple[Transaction, ...]) -> list[int]:
    return [t.occurred_at.hour for t in history]


def _definition(name: str, description: str, **properties: Any) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


DEFINITIONS = [
    _definition(
        "get_spending_baseline",
        "Usual and largest purchase in one category and overall, how the card is usually used, "
        "and at which hours. Use it to judge an unusual amount, hour or entry method.",
        category={"type": "string", "enum": list(CATEGORIES)},
    ),
    _definition(
        "get_recent_transactions",
        "Every charge in the 24 hours before this one, including unconfirmed ones, and up to "
        f"{RECENT_ROWS} before that, each with the time that passed until this charge. "
        "Use it to judge a run of purchases or impossible travel.",
    ),
    _definition(
        "get_merchant_history",
        "Past purchases at the same merchant as this charge.",
    ),
    _definition(
        "get_location_history",
        "Where the card has been used, and travel and lodging purchases in the last "
        f"{TRIP_DAYS} days. Use it to test whether a trip explains a new place.",
    ),
    _definition(
        "get_tip_history",
        "The cardholder's past tips in this category. Use it only when the tip is unusual.",
    ),
    _definition(
        "get_prior_flags",
        "How many of the cardholder's recent charges were flagged and not cleared.",
    ),
]
NAMES = frozenset(d["name"] for d in DEFINITIONS)
