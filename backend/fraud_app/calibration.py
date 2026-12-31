"""How well do the rules separate made-up fraud from made-up normal charges?

    python -m fraud_app.calibration

The charges here are separate from the demo ones. The fraud patterns were invented by the same
author as the rules, so good numbers show that the rules behave sensibly, not that they would
work at a bank.
"""

import random
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fraud_app.scoring.assess import assess
from fraud_app.scoring.models import Assessment, Context, Home, Transaction
from fraud_app.scoring.places import find_place
from fraud_app.seed.generate import make, make_history, one_purchase, pick_habit
from fraud_app.seed.people import DEVON, LUIS, MAYA, PRIYA, Person

TUNE_SEEDS = range(100, 120)  # look at these when changing points
CHECK_SEEDS = range(500, 520)  # report these, and never tune on them
END = date(2027, 1, 15)
CUTOFFS = (30, 40, 50, 60, 70, 80)
Charges = list[Transaction]


def _at(rng: random.Random, first: int, last: int, day: int = 0) -> datetime:
    when = time(rng.randint(first, last), rng.randrange(30))
    return datetime.combine(END + timedelta(days=day), when)


def genuine(rng: random.Random, p: Person) -> dict[str, Charges]:
    """Charges the cardholder really made. The last of each list is the one scored."""
    home = (p.country, p.city)
    routine = one_purchase(rng, END, pick_habit(rng, p.habits), *home, p.currency)
    big = pick_habit(rng, p.habits)
    trip = _at(rng, 11, 21)
    shopping = _at(rng, 11, 18)
    shops = ("Maple Gifts", "Toy Corner", "Paper & Pine")
    return {
        "Ordinary purchase": [routine],
        "Much larger than usual": [
            make(_at(rng, 10, 20), rng.choice(big.merchants), big.category,
                 big.usual_usd * rng.uniform(3, 6), rng.choice(big.entry), *home)
        ],
        "New electronics shop": [
            make(_at(rng, 10, 19), "Circuit Corner", "electronics", rng.uniform(80, 900),
                 rng.choice(("chip", "online")), *home)
        ],
        "First day of a trip abroad": [
            make(trip, "Trattoria Roma", "restaurant", rng.uniform(20, 90), "chip",
                 "IT", "Rome", "EUR")
        ],
        "Three gifts in an hour": [
            make(shopping + timedelta(minutes=15 * i), shop, "clothing", rng.uniform(40, 180),
                 "chip", *home)
            for i, shop in enumerate(shops)
        ],
    }  # fmt: skip


def fraud(rng: random.Random, p: Person) -> dict[str, Charges]:
    """Charges made by someone else. The last of each list is the one scored."""
    home = (p.country, p.city)
    away = rng.choice([c for c in ("Miami", "Los Angeles", "Houston", "Seattle") if c != p.city])
    start = _at(rng, 0, 22)
    targeted = ("electronics", "gift_cards", "money_transfer", "crypto")

    def online(minute: int, usd: float, category: str, name: str) -> Transaction:
        return make(start + timedelta(minutes=minute), name, category, usd, "online", *home)

    spree = [
        online(9 * i, rng.uniform(250, 1200), rng.choice(targeted), f"Web Shop {i}")
        for i in range(1, 4)
    ]
    here = _at(rng, 11, 17)
    # make() takes local clock time, so move 90 real minutes to the other city's clock.
    home_zone, away_zone = (ZoneInfo(find_place("US", c).time_zone) for c in (p.city, away))
    there = here.replace(tzinfo=home_zone) + timedelta(minutes=90)
    there = there.astimezone(away_zone).replace(tzinfo=None)
    return {
        "Stolen card used far away, 90 minutes later": [
            make(here, p.habits[0].merchants[0], p.habits[0].category, p.habits[0].usual_usd,
                 "chip", *home),
            make(there, "Harbor Electronics", "electronics",
                 rng.uniform(400, 2500), "swipe", "US", away),
        ],
        "Test charge, then online spree": [online(0, 1, "other", "QuickPrint"), *spree],
        "Online spree, no test charge": spree,
        "Typed-in card number, large": [
            make(start, "Phone Order Depot", rng.choice(("electronics", "home", "travel")),
                 rng.uniform(400, 2000), "keyed", *home)
        ],
        "Overseas online shop": [
            make(start, "Far Shop", rng.choice(("electronics", "clothing")),
                 rng.uniform(150, 900), "online", "RO", "Bucharest", "EUR")
        ],
        "One small online purchase": [online(0, rng.uniform(15, 60), "clothing", "Web Outlet")],
    }  # fmt: skip


def score_last(p: Person, history: Charges, charges: Charges) -> Assessment:
    place = find_place(p.country, p.city)
    last = charges[-1]
    day_before = last.occurred_at - timedelta(hours=24)
    earlier = [t for t in history if t.occurred_at < last.occurred_at] + charges[:-1]
    context = Context(
        home=Home(p.country, p.currency, place.lat, place.lon),
        history=tuple(history),
        recent=tuple(t for t in earlier if t.occurred_at >= day_before),
    )
    return assess(last, context)


def run(seeds: range) -> tuple[dict[str, list[Assessment]], dict[str, list[Assessment]]]:
    normal, bad = defaultdict(list), defaultdict(list)
    for seed in seeds:
        for person in (MAYA, DEVON, PRIYA, LUIS):
            history = make_history(person, END, seed)
            rng = random.Random(f"calibration:{seed}:{person.username}")  # noqa: S311
            for _ in range(5):
                for group, scores in ((genuine(rng, person), normal), (fraud(rng, person), bad)):
                    for name, charges in group.items():
                        scores[name].append(score_last(person, history, charges))
    return normal, bad


def percent(hits: list[bool]) -> str:
    return f"{100 * sum(hits) / len(hits):.0f}%"


def table(title: str, groups: dict[str, list[Assessment]]) -> str:
    lines = [
        f"| {title} | Charges | " + " | ".join(f"{c}+" for c in CUTOFFS) + " | Flagged |",
        "|---|---|" + "---|" * (len(CUTOFFS) + 1),
    ]
    for name, results in groups.items():
        cells = [percent([r.fraud_score >= c for r in results]) for c in CUTOFFS]
        cells.append(percent([r.flag is not None for r in results]))
        lines.append(f"| {name} | {len(results)} | {' | '.join(cells)} |")
    return "\n".join(lines)


if __name__ == "__main__":
    for label, seeds in (("Tuning set", TUNE_SEEDS), ("Check set", CHECK_SEEDS)):
        normal, bad = run(seeds)
        print(f"\n## {label}\n\n{table('Genuine', normal)}\n\n{table('Fraud', bad)}")
