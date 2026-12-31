"""Fraud signals F1 to F11. Each function returns one Signal, or None when it does not apply."""

from datetime import timedelta
from math import exp, log
from statistics import median, quantiles

from fraud_app.scoring import rules
from fraud_app.scoring.models import IN_PERSON, Context, Signal, TipCheck, Transaction
from fraud_app.scoring.places import distance_km


def _within(charge: Transaction, others: tuple[Transaction, ...], **window: int):
    earliest = charge.occurred_at - timedelta(**window)
    return [t for t in others if t.occurred_at >= earliest]


def large_from(history: tuple[Transaction, ...]) -> float | None:
    """The person's own 90th percentile in US dollars, or None with too little history."""
    if len(history) < rules.AMOUNT_MIN_OVERALL:
        return None
    amounts = [float(t.purchase_usd) for t in history]
    return quantiles(amounts, n=100, method="inclusive")[rules.LARGE_PERCENTILE - 1]


def _is_large(t: Transaction, limit: float | None) -> bool:
    return limit is not None and float(t.purchase_usd) > limit


def amount(charge: Transaction, context: Context) -> Signal | None:
    if len(context.history) < rules.AMOUNT_MIN_OVERALL:
        return None
    same = [t for t in context.history if t.merchant_category == charge.merchant_category]
    in_category = len(same) >= rules.AMOUNT_MIN_IN_CATEGORY
    logs = [
        log(max(float(t.purchase_usd), 0.01)) for t in (same if in_category else context.history)
    ]
    middle = median(logs)
    # 1.4826 makes the median absolute deviation comparable to a standard deviation.
    spread = max(1.4826 * median(abs(x - middle) for x in logs), rules.AMOUNT_MIN_SPREAD)
    deviations = (log(max(float(charge.purchase_usd), 0.01)) - middle) / spread
    for limit, points in rules.AMOUNT_STEPS:
        if deviations >= limit:
            evidence = {
                "purchase_usd": float(charge.purchase_usd),
                "usual_usd": round(exp(middle), 2),
                "deviations": round(deviations, 1),
                "compared_with": charge.merchant_category if in_category else "all categories",
            }
            return Signal("F1", points, evidence)
    return None


def burst(charge: Transaction, context: Context) -> Signal | None:
    limit = large_from(context.history)
    if _is_large(charge, limit):
        window = _within(charge, context.recent, minutes=rules.BURST_LARGE_MINUTES)
        count = 1 + sum(_is_large(t, limit) for t in window)
        if count >= rules.BURST_LARGE_COUNT:
            evidence = {"large_purchases": count, "minutes": rules.BURST_LARGE_MINUTES}
            return Signal("F2", rules.BURST_LARGE_POINTS, evidence)
    count = 1 + len(_within(charge, context.recent, minutes=rules.BURST_ANY_MINUTES))
    if count >= rules.BURST_ANY_COUNT:
        evidence = {"purchases": count, "minutes": rules.BURST_ANY_MINUTES}
        return Signal("F2", rules.BURST_ANY_POINTS, evidence)
    return None


def impossible_travel(charge: Transaction, context: Context) -> Signal | None:
    if charge.location is None:
        return None
    for earlier in reversed(context.recent):
        if earlier.location is None:
            continue
        km = distance_km(earlier.location, charge.location)
        hours = (charge.occurred_at - earlier.occurred_at).total_seconds() / 3600
        if km > rules.TRAVEL_MIN_KM and km > rules.TRAVEL_MAX_KMH * hours:
            evidence = {
                "from": earlier.city,
                "to": charge.city,
                "km": round(km),
                "minutes": round(hours * 60),
            }
            return Signal("F3", rules.TRAVEL_POINTS, evidence)
    return None


def new_place(charge: Transaction, context: Context) -> Signal | None:
    countries = {context.home.country} | {t.country for t in context.history}
    if charge.country not in countries:
        return Signal("F4", rules.NEW_COUNTRY_POINTS, {"new_country": charge.country})
    if charge.location is None:
        return None
    seen = {(context.home.lat, context.home.lon)}
    seen |= {t.location for t in context.history if t.location is not None}
    nearest = min(distance_km(place, charge.location) for place in seen)
    if nearest > rules.NEW_CITY_KM:
        evidence = {"new_city": charge.city, "km_from_nearest_known": round(nearest)}
        return Signal("F4", rules.NEW_CITY_POINTS, evidence)
    return None


def entry_method(charge: Transaction, context: Context) -> Signal | None:
    if charge.entry_method == "keyed":
        return Signal("F5", rules.KEYED_POINTS, {"entry_method": "keyed"})
    if charge.entry_method == "swipe":
        in_person = [t for t in context.history if t.entry_method in IN_PERSON]
        chip = sum(t.entry_method != "swipe" for t in in_person)
        if len(in_person) >= rules.SWIPE_MIN_IN_PERSON and chip >= rules.SWIPE_CHIP_SHARE * len(
            in_person
        ):
            evidence = {"entry_method": "swipe", "usual": "chip or contactless"}
            return Signal("F5", rules.UNUSUAL_SWIPE_POINTS, evidence)
    if (
        charge.entry_method == "online"
        and len(context.history) >= rules.FIRST_ONLINE_MIN_HISTORY
        and not any(t.entry_method == "online" for t in context.history)
    ):
        return Signal("F5", rules.FIRST_ONLINE_POINTS, {"entry_method": "first online purchase"})
    return None


def unusual_hour(charge: Transaction, context: Context) -> Signal | None:
    if len(context.history) < rules.HOUR_MIN_HISTORY:
        return None
    hour = charge.occurred_at.hour
    share = sum(t.occurred_at.hour == hour for t in context.history) / len(context.history)
    if share < rules.HOUR_SHARE:
        evidence = {"local_hour": hour, "share_of_history_percent": round(100 * share, 1)}
        return Signal("F6", rules.HOUR_POINTS, evidence)
    return None


def _known_merchants(context: Context) -> set[str]:
    return {t.merchant_key for t in context.history}


def targeted_category(charge: Transaction, context: Context) -> Signal | None:
    if (
        charge.merchant_category in rules.TARGETED_CATEGORIES
        and charge.merchant_key not in _known_merchants(context)
    ):
        return Signal("F7", rules.TARGETED_POINTS, {"category": charge.merchant_category})
    return None


def trial_charge(charge: Transaction, context: Context) -> Signal | None:
    if not _is_large(charge, large_from(context.history)):
        return None
    for earlier in _within(charge, context.recent, hours=rules.TEST_CHARGE_HOURS):
        if (
            earlier.entry_method == "online"
            and earlier.purchase_usd <= rules.TEST_CHARGE_MAX_USD
            and not any(
                t.merchant_key == earlier.merchant_key and t.occurred_at < earlier.occurred_at
                for t in context.history
            )
        ):
            minutes = (charge.occurred_at - earlier.occurred_at).total_seconds() / 60
            evidence = {
                "small_purchase_usd": float(earlier.purchase_usd),
                "minutes_before": round(minutes),
            }
            return Signal("F8", rules.TEST_CHARGE_POINTS, evidence)
    return None


def new_currency(charge: Transaction, context: Context) -> Signal | None:
    if charge.currency in {context.home.currency} | {t.currency for t in context.history}:
        return None
    return Signal("F9", rules.NEW_CURRENCY_POINTS, {"currency": charge.currency})


def repeat(charge: Transaction, context: Context) -> Signal | None:
    for earlier in _within(charge, context.recent, minutes=rules.REPEAT_MINUTES):
        if (earlier.merchant_key, earlier.purchase_minor, earlier.currency) == (
            charge.merchant_key,
            charge.purchase_minor,
            charge.currency,
        ):
            return Signal("F10", rules.REPEAT_POINTS, {"minutes": rules.REPEAT_MINUTES})
    return None


CHECKS = (
    amount,
    burst,
    impossible_travel,
    new_place,
    entry_method,
    unusual_hour,
    targeted_category,
    trial_charge,
    new_currency,
    repeat,
)


def find_signals(charge: Transaction, context: Context, tip: TipCheck) -> tuple[Signal, ...]:
    signals = [signal for check in CHECKS if (signal := check(charge, context))]
    if tip.outcome == "likely_mistake":
        signals.append(Signal("F11", rules.TIP_MISTAKE_POINTS, {"tip_percent": tip.percent}))
    return tuple(signals)
