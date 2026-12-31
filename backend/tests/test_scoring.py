from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from fraud_app.scoring.assess import assess, bank_risk, flag_for
from fraud_app.scoring.models import Context, Home, Transaction
from fraud_app.scoring.money import from_usd, to_usd
from fraud_app.scoring.places import distance_km, find_place

NOW = datetime(2027, 1, 15, 12, 0, tzinfo=UTC)
CHICAGO = find_place("US", "Chicago")
HOME = Home("US", "USD", CHICAGO.lat, CHICAGO.lon)


def txn(cents=2000, *, minutes_ago=0, days_ago=0, city="Chicago", country="US", **fields):
    place = find_place(country, city)
    values = {
        "occurred_at": NOW - timedelta(days=days_ago, minutes=minutes_ago),
        "merchant_name": "Corner Shop",
        "merchant_category": "grocery",
        "purchase_minor": cents,
        "currency": "USD",
        "country": country,
        "city": city,
        "lat": place.lat,
        "lon": place.lon,
        "entry_method": "chip",
    }
    return Transaction(**(values | fields))


def usual(count=60, **fields):
    """Steady $18 to $22 purchases at noon."""
    return tuple(txn(1800 + 100 * (i % 5), days_ago=count + 1 - i, **fields) for i in range(count))


def codes(charge, *, history=None, recent=(), flags=0):
    context = Context(HOME, usual() if history is None else history, tuple(recent), flags)
    return {s.code: s.points for s in assess(charge, context).signals}


def test_an_ordinary_purchase_has_no_signals():
    assert codes(txn()) == {}


# With identical-looking history the minimum spread applies, so 1 deviation is a factor of e^0.25.
@pytest.mark.parametrize(("cents", "points"), [(3600, None), (3800, 10), (4900, 20), (7100, 30)])
def test_f1_amount_steps(cents, points):
    assert codes(txn(cents)).get("F1") == points


def test_f1_uses_all_categories_when_the_category_is_new_and_needs_ten_purchases():
    charge = txn(50000, merchant_category="travel")
    assert codes(charge)["F1"] == 30
    assert "F1" not in codes(charge, history=usual(9))


def test_f2_three_large_or_five_of_any_size():
    large = [txn(9000, minutes_ago=m, merchant_name=f"S{m}") for m in (50, 30)]
    assert codes(txn(9000), recent=large)["F2"] == 25
    assert "F2" not in codes(txn(9000), recent=large[1:])
    assert "F2" not in codes(txn(1500), recent=large)
    small = [txn(1500 + m, minutes_ago=m) for m in (9, 6, 4, 2)]
    assert codes(txn(1500), recent=small)["F2"] == 15
    assert "F2" not in codes(txn(1500), recent=small[1:])


def test_f3_impossible_travel_needs_two_in_person_purchases():
    miami = txn(city="Miami")
    assert codes(miami, recent=[txn(minutes_ago=40)])["F3"] == 35
    assert "F3" not in codes(miami, recent=[txn(minutes_ago=60 * 5)])
    assert "F3" not in codes(miami, recent=[txn(minutes_ago=40, entry_method="online")])
    assert "F3" not in codes(txn(city="Joliet"), recent=[txn(minutes_ago=5)])


def test_f3_looks_past_the_latest_purchase():
    recent = [txn(minutes_ago=40), txn(minutes_ago=10, city="Miami")]
    assert codes(txn(city="Miami"), recent=recent)["F3"] == 35


def test_f4_new_country_or_distant_city():
    assert codes(txn(city="Toronto", country="CA"))["F4"] == 15
    assert codes(txn(city="Miami"))["F4"] == 8
    assert "F4" not in codes(txn(city="Joliet"))
    been_there = (*usual(), txn(days_ago=30, city="Miami"))
    assert "F4" not in codes(txn(city="Miami"), history=been_there)
    # Home counts as known even for a new account.
    assert "F4" not in codes(txn(), history=())


def test_f5_entry_method():
    assert codes(txn(entry_method="keyed"))["F5"] == 15
    assert codes(txn(entry_method="swipe"))["F5"] == 10
    assert "F5" not in codes(txn(entry_method="swipe"), history=usual(entry_method="swipe"))
    assert codes(txn(entry_method="online"))["F5"] == 10
    assert "F5" not in codes(txn(entry_method="online"), history=usual(entry_method="online"))


def test_f6_uses_the_local_hour():
    assert codes(txn(minutes_ago=60 * 9))["F6"] == 5
    assert "F6" not in codes(txn(minutes_ago=60 * 9), history=usual(40))
    tokyo_noon = datetime.fromisoformat("2027-01-15T12:00:00+09:00")
    assert "F6" not in codes(txn(occurred_at=tokyo_noon))


def test_f7_only_for_new_merchants():
    charge = txn(merchant_category="electronics", merchant_name="Gadget Depot")
    assert codes(charge)["F7"] == 10
    known = (*usual(), replace(charge, merchant_name="  GADGET  depot"))
    assert "F7" not in codes(charge, history=known)


def test_f8_small_test_charge_then_a_large_one():
    test = txn(100, minutes_ago=30, entry_method="online", merchant_name="QuickPix")
    assert codes(txn(9000), recent=[test])["F8"] == 20
    assert "F8" not in codes(txn(2000), recent=[test])
    assert "F8" not in codes(txn(9000), recent=[replace(test, purchase_minor=300)])
    assert "F8" not in codes(txn(9000), recent=[replace(test, entry_method="chip")])
    assert "F8" not in codes(txn(9000), recent=[replace(test, merchant_name="Corner Shop")])


def test_f9_and_f10():
    assert codes(txn(currency="EUR"))["F9"] == 5
    assert codes(txn(), recent=[txn(minutes_ago=5)])["F10"] == 10
    assert "F10" not in codes(txn(), recent=[txn(minutes_ago=11)])
    assert "F10" not in codes(txn(), recent=[txn(2001, minutes_ago=5)])


def tip(tip_cents, cents=10000, *, history=(), **fields):
    charge = txn(cents, merchant_category="restaurant", tip_minor=tip_cents, **fields)
    return assess(charge, Context(HOME, history)).tip


def test_tip_results():
    assert tip(0).outcome == "no_tip"
    assert tip(500, 500).outcome == "usual"  # $5 on $5 is generous, not a mistake
    assert tip(2000).outcome == "usual"
    assert tip(5001).outcome == "likely_mistake"
    assert tip(1500, service_charge_included=True).outcome == "already_included"
    assert tip(900, service_charge_included=True).outcome == "usual"
    assert tip(3000).outcome == "higher_than_usual"
    assert tip(2800).outcome == "usual"  # over 25%, but within 10 points of the default 19%


def test_tip_uses_own_history_and_suggests_an_amount():
    past = usual(3, merchant_category="restaurant", tip_minor=100)
    result = tip(9000, 4500, history=past)
    assert result.usual_from_history and result.suggested_minor == round(4500 * 100 / 1900)
    assert tip(9000, 4500, history=past[:2]).usual_percent == 19.0


def test_tip_mistake_adds_five_fraud_points():
    assert codes(txn(tip_minor=1900)) == {"F11": 5}


def test_low_confidence_and_a_large_total_is_at_least_review():
    result = assess(txn(60000), Context(HOME, usual(8)))
    assert (result.confidence, result.band, result.fraud_score) == ("low", "review", 0)
    assert assess(txn(49999), Context(HOME, usual(8))).band == "low"


def test_bank_risk_parts():
    risk = bank_risk(83, txn(240000, entry_method="swipe"), prior_flags=0)
    assert risk.parts == {"fraud": 50, "exposure": 15, "entry_method": 10, "prior_flags": 0}
    assert risk.score == 75
    assert bank_risk(100, txn(600000, entry_method="keyed"), prior_flags=7).score == 100


def test_flag_says_which_score_caused_it():
    assert flag_for(59, 69) is None
    assert (flag_for(60, 0), flag_for(0, 70), flag_for(60, 70)) == ("fraud", "risk", "both")


def test_fraud_score_stops_at_100():
    recent = [
        txn(100, minutes_ago=50, entry_method="online", merchant_name="QuickPix"),
        *(txn(90000, minutes_ago=m, merchant_name="X") for m in (20, 5)),
    ]
    charge = txn(90000, city="Tokyo", country="JP", currency="JPY", merchant_name="X",
                 merchant_category="crypto", entry_method="swipe")  # fmt: skip
    charge = replace(charge, purchase_minor=13_000_000)
    assert sum(codes(charge, recent=recent).values()) > 100
    assert assess(charge, Context(HOME, usual(), tuple(recent))).fraud_score == 100


def test_money_respects_decimal_places():
    assert to_usd(31000, "JPY") == Decimal("207.70")
    assert to_usd(1000, "KWD") == Decimal("3.25")
    assert from_usd(3.25, "KWD") == 1000


def test_distance_chicago_to_miami():
    miami = find_place("us".upper(), "MIAMI")
    km = distance_km((CHICAGO.lat, CHICAGO.lon), (miami.lat, miami.lon))
    assert km == pytest.approx(1910, abs=20)


def test_bad_transactions_are_refused():
    with pytest.raises(ValueError, match="offset"):
        txn(occurred_at=datetime(2027, 1, 1))  # noqa: DTZ001
    with pytest.raises(ValueError, match="above zero"):
        txn(0)
