"""Save a charge, gather what is known about the cardholder, score it and save the result.

Everything here runs inside `acting_as(...)`, so the database itself limits it to one person.
"""

from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from typing import Any

from psycopg.types.json import Jsonb

from fraud_app.db.session import Connection
from fraud_app.scoring import rules
from fraud_app.scoring.assess import assess
from fraud_app.scoring.models import Assessment, Context, Home, Transaction
from fraud_app.scoring.places import find_place

_COLUMNS = (
    "merchant_name, merchant_category, purchase_minor, tip_minor, service_charge_included, "
    "currency, country, city, lat, lon, entry_method"
)
_INSERT = f"""
    INSERT INTO transactions
        (user_id, occurred_at, local_offset_minutes, total_usd, status, source, dedupe_key,
         {_COLUMNS})
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (user_id, dedupe_key) DO NOTHING
"""  # noqa: S608 - column names are fixed above


def _values(t: Transaction, user_id: int, status: str, source: str, key: str) -> list[Any]:
    offset = int(t.occurred_at.utcoffset().total_seconds() // 60)
    return [
        *(user_id, t.occurred_at, offset, t.total_usd, status, source, key),
        *(t.merchant_name, t.merchant_category, t.purchase_minor, t.tip_minor),
        *(t.service_charge_included, t.currency, t.country, t.city, t.lat, t.lon, t.entry_method),
    ]


def lock_person(db: Connection, user_id: int) -> None:
    """Make other saves for this person wait until this database transaction ends."""
    db.execute("SELECT pg_advisory_xact_lock(7262, %s)", [user_id % 2**31])


def all_charges(db: Connection, user_id: int) -> list[Transaction]:
    rows = db.execute(
        f"SELECT occurred_at, local_offset_minutes, {_COLUMNS} "  # noqa: S608 - fixed names
        "FROM transactions WHERE user_id = %s",
        [user_id],
    )
    return [_transaction(row) for row in rows]


def add_history(
    db: Connection, user_id: int, rows: Iterable[tuple[str, Transaction]], source: str
) -> None:
    """Save posted transactions as (dedupe key, transaction). Repeated keys are skipped."""
    with db.cursor() as cursor:
        cursor.executemany(_INSERT, [_values(t, user_id, "posted", source, k) for k, t in rows])


def _transaction(row: dict[str, Any]) -> Transaction:
    local = timezone(timedelta(minutes=row["local_offset_minutes"]))
    fields = {name.strip(): row[name.strip()] for name in _COLUMNS.split(",")}
    return Transaction(occurred_at=row["occurred_at"].astimezone(local), **fields)


def _is_normal(row: dict[str, Any], day_before: datetime) -> bool:
    if row["status"] != "posted" or row["state"] == "open":
        return False
    # A charge we checked waits a day unless an analyst cleared it. Otherwise the first small
    # purchase of a run of fraud would make the next ones look familiar.
    return not row["checked"] or row["state"] == "cleared" or row["occurred_at"] < day_before


def _earlier(db: Connection, user_id: int, at: datetime, before_id: int) -> list[dict[str, Any]]:
    """Charges before a moment, oldest first, without confirmed fraud."""
    return db.execute(
        f"""
        SELECT t.occurred_at, t.local_offset_minutes, t.status, f.state,
               a.id IS NOT NULL AS checked, {_COLUMNS}
        FROM transactions t LEFT JOIN app_own_flag_states() f ON f.transaction_id = t.id
             LEFT JOIN assessments a ON a.transaction_id = t.id
        WHERE t.user_id = %s AND (t.occurred_at, t.id) < (%s, %s)
          AND f.state IS DISTINCT FROM 'confirmed'
        ORDER BY t.occurred_at, t.id
        """,  # noqa: S608 - column names are fixed above
        [user_id, at, before_id],
    ).fetchall()


def normal_charges(db: Connection, user_id: int, at: datetime) -> list[Transaction]:
    """What counts as normal for this person at a moment."""
    day_before = at - timedelta(hours=24)
    return [_transaction(r) for r in _earlier(db, user_id, at, 0) if _is_normal(r, day_before)]


def load_charge(db: Connection, user_id: int, transaction_id: int) -> Transaction:
    row = db.execute(
        f"SELECT occurred_at, local_offset_minutes, {_COLUMNS} "  # noqa: S608 - fixed names
        "FROM transactions WHERE id = %s AND user_id = %s",
        [transaction_id, user_id],
    ).fetchone()
    if row is None:
        raise LookupError("No such charge for this person")
    return _transaction(row)


def load_context(db: Connection, user_id: int, transaction_id: int) -> Context:
    """What was known just before the given charge. Charges at the same moment go by id."""
    user = db.execute("SELECT * FROM users WHERE id = %s", [user_id]).fetchone()
    charge = db.execute(
        "SELECT occurred_at FROM transactions WHERE id = %s AND user_id = %s",
        [transaction_id, user_id],
    ).fetchone()
    if user is None or charge is None:
        raise LookupError("No such charge for this person")
    at = charge["occurred_at"]
    rows = _earlier(db, user_id, at, transaction_id)
    # A cleared flag was a false alarm, so it does not count against the person.
    prior = db.execute(
        "SELECT count(*) AS n FROM app_own_flag_states() "
        "WHERE state <> 'cleared' AND occurred_at < %s AND occurred_at >= %s",
        [at, at - timedelta(days=rules.PRIOR_FLAG_DAYS)],
    ).fetchone()
    home = find_place(user["home_country"], user["home_city"])
    day_before = at - timedelta(hours=24)
    return Context(
        home=Home(home.country, user["home_currency"], home.lat, home.lon),
        history=tuple(_transaction(r) for r in rows if _is_normal(r, day_before)),
        recent=tuple(_transaction(r) for r in rows if r["occurred_at"] >= day_before),
        prior_flags=prior["n"],
    )


def check_charge(
    db: Connection,
    user_id: int,
    charge: Transaction,
    *,
    source: str,
    dedupe_key: str,
    agents_from: int | None = None,
) -> tuple[int, Assessment] | None:
    """Save a pending charge with its scores and flag. None when the key was already used.

    agents_from: queue it for the agents when it scores at least this. A charge without any
        signal is never queued, because there would be nothing to investigate.
    """
    # One charge at a time per person, so two at once cannot miss each other in the rules.
    lock_person(db, user_id)
    row = db.execute(
        _INSERT + " RETURNING id", _values(charge, user_id, "pending", source, dedupe_key)
    ).fetchone()
    if row is None:
        return None
    transaction_id = row["id"]
    result = assess(charge, load_context(db, user_id, transaction_id))
    tip = result.tip
    assessment_id = db.execute(
        """
        INSERT INTO assessments (transaction_id, base_fraud, final_fraud, fraud_band, confidence,
                                 tip_result, rules_version)
        VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id
        """,
        [
            transaction_id,
            result.fraud_score,
            result.fraud_score,
            result.band,
            result.confidence,
            Jsonb(vars(tip)),
            result.rules_version,
        ],
    ).fetchone()["id"]
    with db.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO assessment_signals (assessment_id, code, points, evidence) "
            "VALUES (%s, %s, %s, %s)",
            [(assessment_id, s.code, s.points, Jsonb(s.evidence)) for s in result.signals],
        )
    db.execute(
        "INSERT INTO bank_risk (assessment_id, risk_score, risk_parts) VALUES (%s, %s, %s)",
        [assessment_id, result.risk.score, Jsonb(result.risk.parts)],
    )
    if result.flag:
        db.execute(
            "INSERT INTO flags (transaction_id, trigger, reason_codes) VALUES (%s, %s, %s)",
            [transaction_id, result.flag, [s.code for s in result.signals]],
        )
    if agents_from is not None and result.signals and result.fraud_score >= agents_from:
        # The agents may still raise a low score, so the worker posts it when they finish.
        db.execute("SELECT app_queue_review(%s, %s)", [assessment_id, source == "form"])
    else:
        db.execute("SELECT app_post_if_low(%s)", [transaction_id])
    return transaction_id, result
