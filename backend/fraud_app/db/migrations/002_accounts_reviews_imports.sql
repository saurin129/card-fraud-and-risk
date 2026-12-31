-- Accounts, analyst decisions, CSV uploads and automatic posting of low-band charges.

-- A new account has no home until the person picks one after their first sign-in.
ALTER TABLE users
    ALTER COLUMN home_country DROP NOT NULL,
    ALTER COLUMN home_city DROP NOT NULL,
    ALTER COLUMN home_currency DROP NOT NULL,
    ALTER COLUMN time_zone DROP NOT NULL;

GRANT UPDATE (home_country, home_city, home_currency, time_zone) ON users TO fraud_app;
CREATE POLICY set_own_home ON users FOR UPDATE TO fraud_app
    USING (id = app_user_id()) WITH CHECK (id = app_user_id());

CREATE TABLE audit_log (
    id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at     timestamptz NOT NULL DEFAULT now(),
    actor  bigint NOT NULL REFERENCES users,
    action text NOT NULL,
    target text NOT NULL
);

-- One row per decision, so an earlier decision is never lost. Notes are for analysts only.
CREATE TABLE flag_reviews (
    id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    flag_id  bigint NOT NULL REFERENCES flags ON DELETE CASCADE,
    reviewer bigint NOT NULL REFERENCES users,
    decision text NOT NULL CHECK (decision IN ('cleared', 'confirmed')),
    note     text NOT NULL CHECK (length(note) BETWEEN 3 AND 1000),
    at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX flag_reviews_by_flag ON flag_reviews (flag_id, id);

-- An uploaded file waits here between preview and confirmation. The text is then removed.
CREATE TABLE imports (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    state      text NOT NULL DEFAULT 'preview' CHECK (state IN ('preview', 'done')),
    csv_text   text,
    summary    jsonb NOT NULL,
    row_errors jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX imports_by_user ON imports (user_id, id);

ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE flag_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE imports ENABLE ROW LEVEL SECURITY;

GRANT SELECT ON flag_reviews TO fraud_app;
CREATE POLICY read_reviews ON flag_reviews FOR SELECT TO fraud_app USING (app_is_analyst());

GRANT SELECT, INSERT, UPDATE, DELETE ON imports TO fraud_app;
CREATE POLICY own_imports ON imports TO fraud_app
    USING (user_id = app_user_id())
    WITH CHECK (user_id = app_user_id() AND NOT app_is_analyst());

-- Called before anyone is signed in, with an ID the sign-in service has just verified.
-- It can only ever create cardholders.
CREATE FUNCTION app_sign_in(sub text, name text) RETURNS bigint
    LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
    AS $$
        INSERT INTO users (cognito_sub, username, display_name) VALUES (sub, name, name)
        ON CONFLICT (cognito_sub) DO UPDATE SET cognito_sub = excluded.cognito_sub
        RETURNING id
    $$;

-- A charge in the low band with no flag becomes part of the person's normal history.
CREATE FUNCTION app_post_if_low(charge bigint) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
    AS $$
        WITH changed AS (
            UPDATE transactions t SET status = 'posted'
            FROM assessments a
            WHERE t.id = charge AND t.user_id = app_user_id() AND t.status = 'pending'
              AND a.transaction_id = t.id AND a.fraud_band = 'low'
              AND NOT EXISTS (SELECT 1 FROM flags f WHERE f.transaction_id = t.id)
            RETURNING 1)
        SELECT EXISTS (SELECT 1 FROM changed)
    $$;

-- The only way to change a flag. False when there is no such flag.
CREATE FUNCTION app_review_flag(flag bigint, new_state text, reason text) RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
    AS $$
    DECLARE charge bigint;
    BEGIN
        IF NOT app_is_analyst() THEN
            RAISE insufficient_privilege USING MESSAGE = 'Only an analyst can review a flag';
        END IF;
        UPDATE flags SET state = new_state WHERE id = flag AND new_state IN ('cleared', 'confirmed')
            RETURNING transaction_id INTO charge;
        IF charge IS NULL THEN
            RETURN false;
        END IF;
        INSERT INTO flag_reviews (flag_id, reviewer, decision, note)
            VALUES (flag, app_user_id(), new_state, reason);
        UPDATE transactions
            SET status = CASE new_state WHEN 'cleared' THEN 'posted' ELSE 'pending' END
            WHERE id = charge;
        INSERT INTO audit_log (actor, action, target)
            VALUES (app_user_id(), 'flag ' || new_state, 'flag ' || flag);
        RETURN true;
    END $$;

REVOKE EXECUTE ON FUNCTION app_sign_in, app_post_if_low, app_review_flag FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app_sign_in, app_post_if_low, app_review_flag TO fraud_app;
