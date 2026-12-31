from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from functools import cached_property
from typing import Any, Literal

from fraud_app.scoring.money import to_usd

EntryMethod = Literal["chip", "contactless", "swipe", "keyed", "online"]
Band = Literal["low", "review", "high"]
Confidence = Literal["low", "medium", "high"]
TipOutcome = Literal["no_tip", "usual", "likely_mistake", "already_included", "higher_than_usual"]
Trigger = Literal["fraud", "risk", "both"]

ENTRY_METHODS = ("chip", "contactless", "swipe", "keyed", "online")
IN_PERSON = frozenset({"chip", "contactless", "swipe"})
CATEGORIES = (
    "grocery",
    "restaurant",
    "coffee",
    "transport",
    "fuel",
    "travel",
    "lodging",
    "electronics",
    "clothing",
    "entertainment",
    "health",
    "home",
    "utilities",
    "gift_cards",
    "money_transfer",
    "crypto",
    "other",
)


@dataclass(frozen=True)
class Transaction:
    """One card charge. `occurred_at` carries the local offset of where it happened."""

    occurred_at: datetime
    merchant_name: str
    merchant_category: str
    purchase_minor: int  # before tip
    currency: str
    country: str
    entry_method: EntryMethod
    tip_minor: int = 0
    service_charge_included: bool = False
    city: str | None = None  # optional for online purchases
    lat: float | None = None
    lon: float | None = None

    def __post_init__(self) -> None:
        if self.occurred_at.utcoffset() is None:
            raise ValueError("occurred_at needs a time zone offset")
        if self.purchase_minor <= 0 or self.tip_minor < 0:
            raise ValueError("purchase must be above zero and tip cannot be negative")

    @cached_property
    def purchase_usd(self) -> Decimal:
        return to_usd(self.purchase_minor, self.currency)

    @cached_property
    def total_usd(self) -> Decimal:
        return to_usd(self.purchase_minor + self.tip_minor, self.currency)

    @property
    def merchant_key(self) -> str:
        return " ".join(self.merchant_name.casefold().split())

    @property
    def tip_percent(self) -> float:
        return 100 * self.tip_minor / self.purchase_minor

    @property
    def location(self) -> tuple[float, float] | None:
        """Where the card physically was. Unknown for online and typed-in charges."""
        if self.entry_method in IN_PERSON and self.lat is not None and self.lon is not None:
            return self.lat, self.lon
        return None


@dataclass(frozen=True)
class Home:
    country: str
    currency: str
    lat: float
    lon: float


@dataclass(frozen=True)
class Context:
    """What is known about the cardholder just before the charge, oldest first.

    history: posted charges with no open or confirmed flag. This defines "normal". Charges
        this app checked join it a day later, or at once when an analyst clears them.
    recent: every charge in the 24 hours before unless confirmed as fraud, so
        a run of fraud is visible while it happens. Never used to define "normal".
    """

    home: Home
    history: tuple[Transaction, ...] = ()
    recent: tuple[Transaction, ...] = ()
    prior_flags: int = 0


@dataclass(frozen=True)
class Signal:
    code: str
    points: int
    evidence: dict[str, Any]


@dataclass(frozen=True)
class TipCheck:
    outcome: TipOutcome
    percent: float
    usual_percent: float
    usual_from_history: bool
    suggested_minor: int | None = None


@dataclass(frozen=True)
class Risk:
    score: int
    parts: dict[str, int]


@dataclass(frozen=True)
class Assessment:
    fraud_score: int
    band: Band
    confidence: Confidence
    signals: tuple[Signal, ...]
    tip: TipCheck
    risk: Risk
    flag: Trigger | None
    rules_version: str
