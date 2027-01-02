"""Background work: takes queued charges and lets the agents review them."""

import logging
import time
from typing import Any

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from fraud_app.agent import flow
from fraud_app.agent.flow import AgentFailed, Facts, Model, Run
from fraud_app.agent.limits import allowed_adjustment
from fraud_app.auth.sessions import Limits, TooMany
from fraud_app.db.charges import load_charge, load_context
from fraud_app.db.session import acting_as
from fraud_app.scoring.assess import band_for, bank_risk, flag_for
from fraud_app.scoring.models import Signal, TipCheck

log = logging.getLogger(__name__)

DAY = 24 * 3600
PER_PERSON, IN_TOTAL = 50, 200
MAX_ATTEMPTS = 2


class Worker:
    def __init__(
        self, pool: ConnectionPool, limits: Limits, client: Model | None, model: str, effort: str
    ) -> None:
        self.pool, self.limits, self.client = pool, limits, client
        self.model, self.effort = model, effort

    def do_one(self) -> bool:
        """Review one waiting charge. False when nothing is waiting."""
        with self.pool.connection() as db:
            job = db.execute("SELECT * FROM app_claim_review()").fetchone()
        if job is None:
            return False
        run = Run(self.model)
        with acting_as(self.pool, job["user_id"], show_risk=True) as db:
            saved = db.execute(
                "SELECT a.*, r.risk_parts, EXISTS (SELECT 1 FROM flags f "
                "WHERE f.transaction_id = a.transaction_id) AS flagged "
                "FROM assessments a JOIN bank_risk r ON r.assessment_id = a.id WHERE a.id = %s",
                [job["assessment_id"]],
            ).fetchone()
            signals = db.execute(
                "SELECT code, points, evidence FROM assessment_signals WHERE assessment_id = %s "
                "ORDER BY points DESC, code",
                [job["assessment_id"]],
            ).fetchall()
            facts = Facts(
                charge=load_charge(db, job["user_id"], job["transaction_id"]),
                context=load_context(db, job["user_id"], job["transaction_id"]),
                signals=tuple(Signal(**s) for s in signals),
                score=saved["base_fraud"],
                confidence=saved["confidence"],
                tip=TipCheck(**saved["tip_result"]),
            )

        # No database connection is held while waiting for the model.
        adjustment, proposed, summary, text = 0, None, None, None
        status, outcome = "done", "done"
        band = saved["fraud_band"]
        try:
            if self.client is None:
                raise AgentFailed("agents are turned off")
            if job["attempts"] > MAX_ATTEMPTS:
                raise AgentFailed("stopped unexpectedly twice")
            self._count(job["user_id"])
            found = flow.investigate(self.client, run, facts, self.effort)
            proposed, summary = found.adjustment, found.summary[:2000]
            adjustment = allowed_adjustment(
                proposed,
                found.reason_codes,
                [s.code for s in facts.signals],
                flagged=saved["flagged"],
            )
        except AgentFailed as error:
            status, outcome = "fallback", str(error)
        score = min(max(saved["base_fraud"] + adjustment, 0), 100)
        if adjustment:
            band = band_for(score, saved["confidence"], facts.charge)
        if status == "done":
            try:
                text = flow.explain(self.client, run, facts, band, self.effort)
            except AgentFailed as error:
                # The investigation still counts, and the page has its own sentences.
                outcome = f"no text for the cardholder: {error}"

        risk = bank_risk(score, facts.charge, facts.context.prior_flags)
        parts = saved["risk_parts"] | {"fraud": risk.parts["fraud"]}
        total = min(sum(parts.values()), 100)
        record: dict[str, Any] = {
            "model": run.model,
            "outcome": outcome,
            "summary": summary,
            "proposed": None if proposed is None else max(-100, min(100, proposed)),
            "steps": run.steps,
            "input_tokens": run.input_tokens,
            "output_tokens": run.output_tokens,
            "duration_ms": round((time.monotonic() - run.started) * 1000),
        }
        with acting_as(self.pool, job["user_id"]) as db:
            db.execute(
                "SELECT app_finish_review(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    *(job["assessment_id"], status, adjustment, band, total, Jsonb(parts)),
                    *(flag_for(score, total), text, Jsonb(record)),
                ],
            )
            db.execute("SELECT app_post_if_low(%s)", [job["transaction_id"]])
        log.info("Reviewed assessment %s, %s: %s", job["assessment_id"], status, outcome)
        return True

    def _count(self, user_id: int) -> None:
        try:
            self.limits.use(f"agent:{user_id}", PER_PERSON, DAY)
            self.limits.use("agent-total", IN_TOTAL, DAY)
        except TooMany as error:
            raise AgentFailed("daily limit reached") from error
