"""Read charges with their results, shaped for whoever is looking."""

from datetime import timedelta, timezone
from decimal import Decimal
from typing import Any

from fraud_app.db.session import Connection
from fraud_app.explain import reason
from fraud_app.scoring.money import CURRENCIES

# Row-level security leaves bank risk and risk-only flags empty for people who may not see them.
SELECT = """
    SELECT t.*, u.username, a.id AS assessment_id, a.base_fraud, a.agent_adjustment,
           a.final_fraud, a.fraud_band, a.confidence, a.tip_result, a.rules_version,
           a.agent_status, a.cardholder_text, r.risk_score, r.risk_parts, f.id AS flag_id,
           f.trigger, f.state AS flag_state, f.created_at AS flagged_at
    FROM transactions t
    JOIN users u ON u.id = t.user_id
    LEFT JOIN assessments a ON a.transaction_id = t.id
    LEFT JOIN bank_risk r ON r.assessment_id = a.id
    LEFT JOIN flags f ON f.transaction_id = t.id
"""


def amount(minor: int, currency: str) -> str:
    places = CURRENCIES[currency][0]
    return str(Decimal(minor).scaleb(-places))


def local_time(row: dict[str, Any]) -> str:
    zone = timezone(timedelta(minutes=row["local_offset_minutes"]))
    return row["occurred_at"].astimezone(zone).isoformat()


def tip_json(tip: dict[str, Any], currency: str) -> dict[str, Any]:
    shown = dict(tip)
    suggested = shown.pop("suggested_minor")
    shown["suggested_amount"] = None if suggested is None else amount(suggested, currency)
    return shown


def charge_json(row: dict[str, Any], *, analyst: bool) -> dict[str, Any]:
    currency = row["currency"]
    result = {
        "id": row["id"],
        "transaction_time": local_time(row),
        "merchant_name": row["merchant_name"],
        "merchant_category": row["merchant_category"],
        "purchase_amount": amount(row["purchase_minor"], currency),
        "tip_amount": amount(row["tip_minor"], currency),
        "total_amount": amount(row["purchase_minor"] + row["tip_minor"], currency),
        "total_usd": str(row["total_usd"]),
        "service_charge_included": row["service_charge_included"],
        "currency": currency,
        "country": row["country"],
        "city": row["city"],
        "entry_method": row["entry_method"],
        "status": row["status"],
        "assessment": None,
        "flag": None,
    }
    if analyst:
        result["username"] = row["username"]
    if row["assessment_id"] is not None:
        result["assessment"] = {
            "id": row["assessment_id"],
            "fraud_score": row["final_fraud"],
            "band": row["fraud_band"],
            "confidence": row["confidence"],
            "tip": tip_json(row["tip_result"], currency),
            "agent_status": row["agent_status"],
            "explanation": row["cardholder_text"],
        }
        if row["risk_score"] is not None:
            result["assessment"]["bank_risk"] = {
                "score": row["risk_score"],
                "parts": row["risk_parts"],
            }
    if row["flag_id"] is not None:
        result["flag"] = {"state": row["flag_state"], "flagged_at": row["flagged_at"]}
        # The trigger says whether bank risk was involved, so it goes only with the risk score.
        if row["risk_score"] is not None:
            result["flag"] |= {"id": row["flag_id"], "trigger": row["trigger"]}
    return result


def signals(db: Connection, assessment_id: int) -> list[dict[str, Any]]:
    return db.execute(
        "SELECT code, points, evidence FROM assessment_signals WHERE assessment_id = %s "
        "ORDER BY points DESC, code",
        [assessment_id],
    ).fetchall()


def agent_run(db: Connection, assessment_id: int) -> dict[str, Any] | None:
    """What the agents did, for analysts."""
    return db.execute(
        "SELECT model, outcome, summary, proposed, steps, input_tokens, output_tokens, "
        "duration_ms FROM agent_runs WHERE assessment_id = %s ORDER BY id DESC LIMIT 1",
        [assessment_id],
    ).fetchone()


def one_charge(db: Connection, transaction_id: int, *, analyst: bool) -> dict[str, Any] | None:
    """A charge with its reasons. None when it does not exist or belongs to someone else."""
    row = db.execute(SELECT + " WHERE t.id = %s", [transaction_id]).fetchone()
    if row is None:
        return None
    result = charge_json(row, analyst=analyst)
    if result["assessment"]:
        found = signals(db, row["assessment_id"])
        result["assessment"]["reasons"] = [reason(s["code"], s["evidence"]) for s in found]
        if analyst:
            result["assessment"] |= {
                "signals": found,
                "base_fraud_score": row["base_fraud"],
                "agent_adjustment": row["agent_adjustment"],
                "agent_run": agent_run(db, row["assessment_id"]),
                "rules_version": row["rules_version"],
            }
    return result
