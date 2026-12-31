"""The five made-up cardholders. Names, merchants and habits are all invented."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Habit:
    category: str
    weight: int  # how often, compared with the other habits
    usual_usd: float
    merchants: tuple[str, ...]
    hours: tuple[int, int]  # local time, first and last hour
    entry: tuple[str, ...] = ("chip", "chip", "contactless")
    spread: float = 0.35  # variation of the amount on the log scale
    tip_percent: float = 0


@dataclass(frozen=True)
class Trip:
    days_before_end: int
    days: int
    country: str
    city: str
    currency: str


@dataclass(frozen=True)
class Person:
    username: str
    display_name: str
    country: str
    city: str
    currency: str
    habits: tuple[Habit, ...]
    trips: tuple[Trip, ...] = ()
    days: int = 180
    per_day: float = 1.4
    exact_count: int | None = None
    abroad: tuple[Habit, ...] = field(default=())


MAYA = Person(
    username="maya.r",
    display_name="Maya R.",
    country="US",
    city="Chicago",
    currency="USD",
    habits=(
        Habit("grocery", 9, 42, ("Lakeside Market", "Corner Pantry"), (8, 20)),
        Habit("coffee", 7, 6, ("Blue Kettle", "Second Bell Coffee"), (6, 16), tip_percent=15),
        Habit("restaurant", 4, 28, ("Noodle House", "Pilsen Grill"), (11, 21), tip_percent=18),
        Habit("transport", 5, 5, ("City Transit",), (6, 20), ("contactless",), 0.2),
        Habit("home", 2, 35, ("Classroom Supply", "Handy Hardware"), (9, 19)),
        Habit("utilities", 1, 70, ("Prairie Electric",), (9, 18), ("online",), 0.15),
        Habit("clothing", 1, 45, ("Thread & Co",), (10, 19), ("online", "chip")),
    ),
)

DEVON = Person(
    username="devon.k",
    display_name="Devon K.",
    country="US",
    city="New York City",
    currency="USD",
    habits=(
        Habit("restaurant", 7, 45, ("Harbor Table", "Olive & Ash"), (11, 22), tip_percent=20),
        Habit("coffee", 6, 7, ("Union Espresso",), (6, 17), tip_percent=15),
        Habit("grocery", 4, 50, ("Uptown Grocer",), (9, 21)),
        Habit("transport", 5, 24, ("Metro Cars", "Airport Express"), (5, 23), ("online",)),
        Habit("travel", 2, 420, ("Northline Airways", "Skybridge Air"), (8, 22), ("online",), 0.5),
    ),
    abroad=(
        Habit("lodging", 3, 230, ("Station Hotel", "Hotel Meridian"), (14, 23), spread=0.3),
        Habit("restaurant", 6, 40, ("Old Town Bistro", "Market Hall Kitchen"), (11, 22)),
        Habit("transport", 4, 18, ("City Taxi",), (6, 23), ("contactless",)),
        Habit("coffee", 4, 6, ("Corner Espresso",), (6, 17), ("contactless",)),
    ),
    trips=(
        Trip(165, 6, "GB", "London", "GBP"),
        Trip(140, 5, "FR", "Paris", "EUR"),
        Trip(112, 7, "SG", "Singapore", "SGD"),
        Trip(84, 5, "DE", "Berlin", "EUR"),
        Trip(55, 6, "GB", "London", "GBP"),
        Trip(27, 6, "CA", "Toronto", "CAD"),
    ),
    per_day=1.6,
)

PRIYA = Person(
    username="priya.s",
    display_name="Priya S.",
    country="US",
    city="Austin",
    currency="USD",
    habits=(
        Habit("restaurant", 9, 44, ("Barton Diner", "Red River Tacos"), (11, 22), tip_percent=18),
        Habit("coffee", 5, 6, ("Moonlight Coffee",), (7, 16), tip_percent=16),
        Habit("entertainment", 3, 30, ("Sixth Street Music", "Lone Star Cinema"), (17, 23)),
        Habit("grocery", 5, 55, ("Hill Country Foods",), (9, 21)),
        Habit("fuel", 3, 38, ("Bluebonnet Fuel",), (7, 20), spread=0.2),
        Habit("clothing", 2, 60, ("South Lamar Threads",), (10, 20), ("online", "chip")),
    ),
)

LUIS = Person(
    username="luis.m",
    display_name="Luis M.",
    country="US",
    city="Miami",
    currency="USD",
    habits=(
        Habit("grocery", 7, 48, ("FreshCart Online",), (8, 22), ("online",)),
        Habit("entertainment", 5, 14, ("StreamBox", "PlayArcade"), (12, 23), ("online",), 0.25),
        Habit("clothing", 4, 52, ("Coastal Outfitters", "SoleMates"), (10, 23), ("online",)),
        Habit("restaurant", 5, 27, ("Calle Ocho Eats",), (11, 22), ("online",), tip_percent=15),
        Habit("home", 3, 38, ("HomeNest Online",), (9, 23), ("online",)),
        Habit("fuel", 2, 40, ("Biscayne Gas",), (7, 20), ("chip",), 0.2),
    ),
)

HANA = Person(
    username="hana.o",
    display_name="Hana O.",
    country="US",
    city="Seattle",
    currency="USD",
    habits=(
        Habit("grocery", 4, 40, ("Pike Provisions",), (9, 20)),
        Habit("coffee", 3, 6, ("Rainy Day Roasters",), (7, 15), tip_percent=15),
        Habit("restaurant", 2, 26, ("Ballard Noodle Bar",), (11, 21), tip_percent=18),
    ),
    days=12,
    exact_count=8,
)

PEOPLE = (MAYA, DEVON, PRIYA, LUIS, HANA)
