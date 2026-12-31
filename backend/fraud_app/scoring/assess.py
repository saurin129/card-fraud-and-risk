from fraud_app.scoring import rules
from fraud_app.scoring.fraud import find_signals
from fraud_app.scoring.models import (
    Assessment,
    Band,
    Confidence,
    Context,
    Risk,
    Transaction,
    Trigger,
)
from fraud_app.scoring.tips import check_tip


def confidence_for(history_count: int) -> Confidence:
    if history_count >= rules.CONFIDENCE_HIGH_FROM:
        return "high"
    return "medium" if history_count >= rules.CONFIDENCE_MEDIUM_FROM else "low"


def band_for(score: int, confidence: Confidence, charge: Transaction) -> Band:
    if score >= rules.HIGH_FROM:
        return "high"
    unsure = confidence == "low" and charge.total_usd >= rules.LOW_CONFIDENCE_REVIEW_USD
    return "review" if score >= rules.REVIEW_FROM or unsure else "low"


def bank_risk(fraud_score: int, charge: Transaction, prior_flags: int) -> Risk:
    flags = rules.PRIOR_FLAG_POINTS
    parts = {
        # Whole-number arithmetic, halves round up.
        "fraud": (fraud_score * rules.RISK_FRAUD_PERCENT + 50) // 100,
        "exposure": next((p for usd, p in rules.EXPOSURE_STEPS if charge.total_usd >= usd), 0),
        "entry_method": rules.RISK_ENTRY_POINTS[charge.entry_method],
        "prior_flags": flags[min(prior_flags, len(flags) - 1)],
    }
    return Risk(min(sum(parts.values()), 100), parts)


def flag_for(fraud_score: int, risk_score: int) -> Trigger | None:
    fraud, risk = fraud_score >= rules.FLAG_FRAUD_FROM, risk_score >= rules.FLAG_RISK_FROM
    if fraud and risk:
        return "both"
    return "fraud" if fraud else "risk" if risk else None


def assess(charge: Transaction, context: Context) -> Assessment:
    tip = check_tip(charge, context)
    signals = find_signals(charge, context, tip)
    fraud_score = min(sum(s.points for s in signals), 100)
    confidence = confidence_for(len(context.history))
    risk = bank_risk(fraud_score, charge, context.prior_flags)
    return Assessment(
        fraud_score=fraud_score,
        band=band_for(fraud_score, confidence, charge),
        confidence=confidence,
        signals=signals,
        tip=tip,
        risk=risk,
        flag=flag_for(fraud_score, risk.score),
        rules_version=rules.RULES_VERSION,
    )
