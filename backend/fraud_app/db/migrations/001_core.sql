-- Core tables and row-level security.
-- The app connects as fraud_app, which owns nothing, so every policy below applies to it.
-- For each database transaction the app sets app.user_id, and app.show_risk in demo mode.
-- If app.user_id is not set, no rows are visible.

CREATE TABLE users (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cognito_sub   text UNIQUE,  -- empty for mock users until their sign-in exists
    username      text NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9._]{3,20}$'),
    role          text NOT NULL DEFAULT 'cardholder' CHECK (role IN ('cardholder', 'analyst')),
    display_name  text NOT NULL,
    home_country  text NOT NULL,
    home_city     text NOT NULL,
    home_currency text NOT NULL,
    time_zone     text NOT NULL
);

CREATE TABLE transactions (
    id                      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id                 bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    occurred_at             timestamptz NOT NULL,
    local_offset_minutes    smallint NOT NULL,
    merchant_name           text NOT NULL,
    merchant_category       text NOT NULL,
    purchase_minor          bigint NOT NULL CHECK (purchase_minor > 0),
    tip_minor               bigint NOT NULL DEFAULT 0 CHECK (tip_minor >= 0),
    service_charge_included boolean NOT NULL DEFAULT false,
    currency                text NOT NULL,
    total_usd               numeric(14, 2) NOT NULL,
    country                 text NOT NULL,
    city                    text,
    lat                     double precision,
    lon                     double precision,
    entry_method            text NOT NULL
        CHECK (entry_method IN ('chip', 'contactless', 'swipe', 'keyed', 'online')),
    status                  text NOT NULL CHECK (status IN ('posted', 'pending')),
    source                  text NOT NULL CHECK (source IN ('form', 'csv', 'seed')),
    dedupe_key              text NOT NULL,
    created_at              timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id, dedupe_key)
);
CREATE INDEX transactions_by_time ON transactions (user_id, occurred_at, id);

CREATE TABLE assessments (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transaction_id   bigint NOT NULL UNIQUE REFERENCES transactions ON DELETE CASCADE,
    base_fraud       smallint NOT NULL CHECK (base_fraud BETWEEN 0 AND 100),
    agent_adjustment smallint NOT NULL DEFAULT 0 CHECK (agent_adjustment BETWEEN -10 AND 10),
    final_fraud      smallint NOT NULL CHECK (final_fraud BETWEEN 0 AND 100),
    fraud_band       text NOT NULL CHECK (fraud_band IN ('low', 'review', 'high')),
    confidence       text NOT NULL CHECK (confidence IN ('low', 'medium', 'high')),
    tip_result       jsonb NOT NULL,
    rules_version    text NOT NULL,
    agent_status     text NOT NULL DEFAULT 'not_run'
        CHECK (agent_status IN ('not_run', 'queued', 'done', 'fallback')),
    created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE assessment_signals (
    assessment_id bigint NOT NULL REFERENCES assessments ON DELETE CASCADE,
    code          text NOT NULL,
    points        smallint NOT NULL,
    evidence      jsonb NOT NULL,
    PRIMARY KEY (assessment_id, code)
);

-- Separate from assessments so that cardholders can be kept out of it.
CREATE TABLE bank_risk (
    assessment_id bigint PRIMARY KEY REFERENCES assessments ON DELETE CASCADE,
    risk_score    smallint NOT NULL CHECK (risk_score BETWEEN 0 AND 100),
    risk_parts    jsonb NOT NULL
);

CREATE TABLE flags (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transaction_id bigint NOT NULL UNIQUE REFERENCES transactions ON DELETE CASCADE,
    trigger        text NOT NULL CHECK (trigger IN ('fraud', 'risk', 'both')),
    reason_codes   text[] NOT NULL,
    state          text NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'cleared', 'confirmed')),
    created_at     timestamptz NOT NULL DEFAULT now()
);

-- Helpers. SECURITY DEFINER ones run as the table owner, so each checks the caller itself.

CREATE FUNCTION app_user_id() RETURNS bigint LANGUAGE sql STABLE
    RETURN nullif(current_setting('app.user_id', true), '')::bigint;

CREATE FUNCTION app_show_risk() RETURNS boolean LANGUAGE sql STABLE
    RETURN coalesce(current_setting('app.show_risk', true), '') = 'on';

CREATE FUNCTION app_is_analyst() RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
    AS $$ SELECT EXISTS (SELECT 1 FROM users WHERE id = app_user_id() AND role = 'analyst') $$;

-- Which of the caller's own charges must stay out of "normal", and their flag state. Risk-only
-- flags are hidden from cardholders, but scoring still has to respect them.
CREATE FUNCTION app_own_flag_states()
    RETURNS TABLE (transaction_id bigint, occurred_at timestamptz, state text)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
    AS $$
        SELECT f.transaction_id, t.occurred_at, f.state
        FROM flags f JOIN transactions t ON t.id = f.transaction_id
        WHERE t.user_id = app_user_id()
    $$;

REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO fraud_app;

ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE assessments ENABLE ROW LEVEL SECURITY;
ALTER TABLE assessment_signals ENABLE ROW LEVEL SECURITY;
ALTER TABLE bank_risk ENABLE ROW LEVEL SECURITY;
ALTER TABLE flags ENABLE ROW LEVEL SECURITY;

GRANT USAGE ON SCHEMA public TO fraud_app;
GRANT SELECT ON users TO fraud_app;
GRANT SELECT, INSERT ON transactions, assessments, assessment_signals, bank_risk, flags TO fraud_app;

CREATE POLICY read_users ON users FOR SELECT TO fraud_app
    USING (id = app_user_id() OR app_is_analyst());

CREATE POLICY read_transactions ON transactions FOR SELECT TO fraud_app
    USING (user_id = app_user_id() OR app_is_analyst());
-- Analysts cannot add charges, so the reviewer never changes the evidence.
CREATE POLICY add_transactions ON transactions FOR INSERT TO fraud_app
    WITH CHECK (user_id = app_user_id() AND NOT app_is_analyst());

-- The subqueries below are themselves filtered by the policies above.
CREATE POLICY read_assessments ON assessments FOR SELECT TO fraud_app
    USING (transaction_id IN (SELECT id FROM transactions));
CREATE POLICY add_assessments ON assessments FOR INSERT TO fraud_app
    WITH CHECK (transaction_id IN (SELECT id FROM transactions WHERE user_id = app_user_id()));

CREATE POLICY read_signals ON assessment_signals FOR SELECT TO fraud_app
    USING (assessment_id IN (SELECT id FROM assessments));
CREATE POLICY add_signals ON assessment_signals FOR INSERT TO fraud_app
    WITH CHECK (assessment_id IN (
        SELECT a.id FROM assessments a JOIN transactions t ON t.id = a.transaction_id
        WHERE t.user_id = app_user_id()));

CREATE POLICY read_bank_risk ON bank_risk FOR SELECT TO fraud_app
    USING ((app_is_analyst() OR app_show_risk())
        AND assessment_id IN (SELECT id FROM assessments));
CREATE POLICY add_bank_risk ON bank_risk FOR INSERT TO fraud_app
    WITH CHECK (assessment_id IN (
        SELECT a.id FROM assessments a JOIN transactions t ON t.id = a.transaction_id
        WHERE t.user_id = app_user_id()));

CREATE POLICY read_flags ON flags FOR SELECT TO fraud_app
    USING ((app_is_analyst() OR app_show_risk() OR trigger <> 'risk')
        AND transaction_id IN (SELECT id FROM transactions));
CREATE POLICY add_flags ON flags FOR INSERT TO fraud_app
    WITH CHECK (state = 'open'
        AND transaction_id IN (SELECT id FROM transactions WHERE user_id = app_user_id()));
