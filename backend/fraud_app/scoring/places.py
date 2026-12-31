"""City list with coordinates, bundled so no outside lookup is needed.

Data: GeoNames (https://www.geonames.org), CC BY 4.0, larger cities only.
"""

import csv
from dataclasses import dataclass
from functools import lru_cache
from math import asin, cos, radians, sin, sqrt
from pathlib import Path


@dataclass(frozen=True)
class Place:
    country: str
    city: str
    lat: float
    lon: float
    time_zone: str


@lru_cache
def all_places() -> dict[tuple[str, str], Place]:
    with (Path(__file__).parent / "cities.csv").open(encoding="utf-8", newline="") as file:
        return {
            (row["country"], row["city"].casefold()): Place(
                row["country"],
                row["city"],
                float(row["lat"]),
                float(row["lon"]),
                row["time_zone"],
            )
            for row in csv.DictReader(file)
        }


def find_place(country: str, city: str) -> Place:
    """Raises KeyError when the city is not in the list."""
    return all_places()[country, city.casefold()]


def distance_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance between two (lat, lon) points."""
    lat1, lon1, lat2, lon2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(h))
