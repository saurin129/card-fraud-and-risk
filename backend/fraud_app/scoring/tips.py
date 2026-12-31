from collections.abc import Iterable
from statistics import median

from fraud_app.scoring import rules
from fraud_app.scoring.models import Context, TipCheck, Transaction
from fraud_app.scoring.money import to_usd


def check_tip(charge: Transaction, context: Context) -> TipCheck:
    return check_tip_against(charge, context.history)


def check_tip_against(charge: Transaction, history: Iterable[Transaction]) -> TipCheck:
    past = [
        t.tip_percent
        for t in history
        if t.tip_minor > 0 and t.merchant_category == charge.merchant_category
    ]
    from_history = len(past) >= rules.TIP_MIN_HISTORY
    usual = median(past) if from_history else rules.TIP_DEFAULT_PERCENT
    percent = charge.tip_percent
    suggested = None

    if charge.tip_minor == 0:
        outcome = "no_tip"
    elif to_usd(charge.tip_minor, charge.currency) <= rules.TIP_SMALL_USD:
        outcome = "usual"
    elif percent > rules.TIP_MISTAKE_PERCENT or percent >= rules.TIP_MISTAKE_TIMES_USUAL * usual:
        outcome = "likely_mistake"
        suggested = round(charge.purchase_minor * usual / 100)
    elif charge.service_charge_included and percent > rules.TIP_WITH_SERVICE_PERCENT:
        outcome = "already_included"
    elif percent > rules.TIP_HIGH_PERCENT and percent > usual + rules.TIP_HIGH_OVER_USUAL:
        outcome = "higher_than_usual"
    else:
        outcome = "usual"
    return TipCheck(outcome, round(percent, 1), round(usual, 1), from_history, suggested)
