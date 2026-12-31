"""Make repeatable past transactions and the five demo charges."""

import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from math import exp
from zoneinfo import ZoneInfo

from fraud_app.scoring.models import EntryMethod, Transaction
from fraud_app.scoring.money import from_usd
from fraud_app.scoring.places import find_place
from fraud_app.seed.people import DEVON, HANA, LUIS, MAYA, PRIYA, Habit, Person

SEED = 20270101


def make(
    when: datetime,
    merchant: str,
    category: str,
    usd: float,
    entry: EntryMethod,
    country: str,
    city: str,
    currency: str = "USD",
    tip_percent: float = 0,
) -> Transaction:
    """`when` is the local clock time in that city."""
    place = find_place(country, city)
    purchase = max(from_usd(usd, currency), 1)
    online = entry == "online"
    return Transaction(
        occurred_at=when.replace(tzinfo=ZoneInfo(place.time_zone)),
        merchant_name=merchant,
        merchant_category=category,
        purchase_minor=purchase,
        tip_minor=round(purchase * tip_percent / 100),
        currency=currency,
        country=country,
        city=None if online else place.city,
        lat=None if online else place.lat,
        lon=None if online else place.lon,
        entry_method=entry,
    )


def one_purchase(
    rng: random.Random, day: date, habit: Habit, country: str, city: str, currency: str
) -> Transaction:
    first, last = habit.hours
    when = datetime.combine(day, time(rng.randint(first, last), rng.randrange(60)))
    tips = habit.tip_percent and rng.random() < 0.85
    return make(
        when,
        rng.choice(habit.merchants),
        habit.category,
        habit.usual_usd * exp(rng.gauss(0, habit.spread)),
        rng.choice(habit.entry),
        country,
        city,
        currency,
        max(rng.gauss(habit.tip_percent, 2), 1) if tips else 0,
    )


def pick_habit(rng: random.Random, habits: tuple[Habit, ...]) -> Habit:
    return rng.choices(habits, [h.weight for h in habits])[0]


def make_history(person: Person, end: date, seed: int = SEED) -> list[Transaction]:
    """Posted purchases for the days before `end`, oldest first."""
    rng = random.Random(f"{seed}:{person.username}")  # noqa: S311 - mock data, not security
    made: list[Transaction] = []
    for back in range(person.days, 0, -1):
        day = end - timedelta(days=back)
        trip = next((t for t in person.trips if 0 <= t.days_before_end - back <= t.days + 1), None)
        habits, where = person.habits, (person.country, person.city, person.currency)
        if trip:
            # First and last day are spent flying, so nobody is in two cities at once.
            if trip.days_before_end - back in (0, trip.days + 1):
                continue
            habits, where = person.abroad, (trip.country, trip.city, trip.currency)
        count = int(person.per_day) + (rng.random() < person.per_day % 1)
        made += [one_purchase(rng, day, pick_habit(rng, habits), *where) for _ in range(count)]
    made.sort(key=lambda t: t.occurred_at)
    return made[-person.exact_count :] if person.exact_count else made


@dataclass(frozen=True)
class Demo:
    person: Person
    just_before: tuple[Transaction, ...]  # posted, genuine
    charges: tuple[Transaction, ...]  # checked in order; the last one is the demo charge


def demos(day: date) -> tuple[Demo, ...]:
    def at(hour: int, minute: int = 0) -> datetime:
        return datetime.combine(day, time(hour, minute))

    return (
        Demo(
            MAYA,
            (make(at(12, 0), "Lakeside Market", "grocery", 38.5, "chip", "US", "Chicago"),),
            # Miami is one hour ahead of Chicago, so this is 40 minutes later.
            (make(at(13, 40), "Bayside Electronics", "electronics", 2400, "swipe", "US", "Miami"),),
        ),
        Demo(
            DEVON,
            (),
            (
                make(
                    at(19, 5),
                    "Shinagawa Garden Hotel",
                    "lodging",
                    215,
                    "chip",
                    "JP",
                    "Tokyo",
                    "JPY",
                ),
            ),
        ),
        Demo(
            PRIYA,
            (),
            (
                make(
                    at(19, 30), "Barton Diner", "restaurant", 45, "chip", "US", "Austin", "USD", 200
                ),
            ),
        ),
        Demo(
            LUIS,
            (),
            (
                make(at(14, 0), "QuickPix Prints", "other", 1, "online", "US", "Miami"),
                make(at(14, 8), "Gadget Depot", "electronics", 620, "online", "US", "Miami"),
                make(at(14, 17), "GiftCard Hub", "gift_cards", 780, "online", "US", "Miami"),
                make(at(14, 26), "Volt Superstore", "electronics", 940, "online", "US", "Miami"),
            ),
        ),
        Demo(
            HANA,
            (),
            (make(at(15, 20), "Emerald Electronics", "electronics", 600, "chip", "US", "Seattle"),),
        ),
    )
