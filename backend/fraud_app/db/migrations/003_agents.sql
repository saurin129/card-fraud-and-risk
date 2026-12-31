-- The background agents: a queue, a record of every run, and the text for the cardholder.

ALTER TABLE assessments ADD COLUMN cardholder_text text CHECK (length(cardholder_text) <= 1000);

-- One row per charge that waits for the agents. The row is removed when they finish.
CREATE TABLE agent_jobs (
    assessment_id bigint PRIMARY KEY REFERENCES assessments ON DELETE CASCADE,
    user_id       bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    urgent        boolean NOT NULL,  -- someone is watching the page
    queued_at     timestamptz NOT NULL DEFAULT now(),
    claimed_at    timestamptz,
    attempts      smallint NOT NULL DEFAULT 0
);

-- For analysts only. The summary may mention earlier flags, which a cardholder must not see.
CREATE TABLE agent_runs (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    assessment_id bigint NOT NULL REFERENCES assessments ON DELETE CASCADE,
    model         text NOT NULL,
    outcome       text NOT NULL,
    summary       text,
    proposed      smallint,
    steps         jsonb NOT NULL,
    input_tokens  integer NOT NULL,
    output_tokens integer NOT NULL,
    duration_ms   integer NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX agent_runs_by_assessment ON agent_runs (assessment_id, id);

ALTER TABLE agent_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_runs ENABLE ROW LEVEL SECURITY;

GRANT SELECT ON agent_runs TO fraud_app;
CREATE POLICY read_runs ON agent_runs FOR SELECT TO fraud_app USING (app_is_analyst());

-- Ask for a review of one of the caller's own charges.
CREATE FUNCTION app_queue_review(assessment bigint, is_urgent boolean) RETURNS void
    LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
    AS $$
        WITH mine AS (
            UPDATE assessments a SET agent_status = 'queued'
            FROM transactions t
            WHERE a.id = assessment AND t.id = a.transaction_id
              AND t.user_id = app_user_id() AND a.agent_status = 'not_run'
            RETURNING a.id, t.user_id)
        INSERT INTO agent_jobs (assessment_id, user_id, urgent)
        SELECT id, user_id, is_urgent FROM mine
    $$;

-- Take the next job. A job whose worker died becomes free again after three minutes.
CREATE FUNCTION app_claim_review()
    RETURNS TABLE (assessment_id bigint, transaction_id bigint, user_id bigint, attempts smallint)
    LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
    AS $$
        WITH next AS (
            SELECT j.assessment_id FROM agent_jobs j
            WHERE j.claimed_at IS NULL OR j.claimed_at < now() - interval '3 minutes'
            ORDER BY j.urgent DESC, j.queued_at
            LIMIT 1 FOR UPDATE SKIP LOCKED)
        UPDATE agent_jobs j SET claimed_at = now(), attempts = j.attempts + 1
        FROM next, assessments a
        WHERE j.assessment_id = next.assessment_id AND a.id = j.assessment_id
        RETURNING j.assessment_id, a.transaction_id, j.user_id, j.attempts
    $$;

-- Save the result once. False when another worker already did. The agents can add a flag but
-- never remove one, and a charge an analyst has already decided keeps its scores.
CREATE FUNCTION app_finish_review(
    assessment bigint, new_status text, adjustment integer, new_band text, new_risk integer,
    new_parts jsonb, new_trigger text, new_text text, run jsonb) RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
    AS $$
    DECLARE
        charge bigint;
        decided boolean;
    BEGIN
        DELETE FROM agent_jobs j WHERE j.assessment_id = assessment AND j.user_id = app_user_id();
        IF NOT FOUND THEN
            RETURN false;
        END IF;
        SELECT transaction_id INTO charge FROM assessments WHERE id = assessment FOR UPDATE;
        PERFORM 1 FROM flags WHERE transaction_id = charge FOR UPDATE;
        decided := EXISTS (SELECT 1 FROM flags WHERE transaction_id = charge AND state <> 'open');

        UPDATE assessments SET agent_status = new_status, cardholder_text = new_text
            WHERE id = assessment;
        IF adjustment <> 0 AND NOT decided THEN
            UPDATE assessments
                SET agent_adjustment = adjustment, fraud_band = new_band,
                    final_fraud = least(greatest(base_fraud + adjustment, 0), 100)
                WHERE id = assessment;
            UPDATE bank_risk SET risk_score = new_risk, risk_parts = new_parts
                WHERE assessment_id = assessment;
            IF new_trigger IS NOT NULL THEN
                INSERT INTO flags (transaction_id, trigger, reason_codes)
                    SELECT charge, new_trigger, array_agg(code ORDER BY code)
                    FROM assessment_signals WHERE assessment_id = assessment
                ON CONFLICT (transaction_id) DO UPDATE SET trigger = excluded.trigger;
            END IF;
        END IF;
        INSERT INTO agent_runs (assessment_id, model, outcome, summary, proposed, steps,
                                input_tokens, output_tokens, duration_ms)
            VALUES (assessment, run->>'model', run->>'outcome', run->>'summary',
                    (run->>'proposed')::smallint, run->'steps', (run->>'input_tokens')::integer,
                    (run->>'output_tokens')::integer, (run->>'duration_ms')::integer);
        RETURN true;
    END $$;

REVOKE EXECUTE ON FUNCTION app_queue_review, app_claim_review, app_finish_review FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app_queue_review, app_claim_review, app_finish_review TO fraud_app;
