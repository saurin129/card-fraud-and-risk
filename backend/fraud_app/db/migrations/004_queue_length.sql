-- How many charges wait for the agents. The workers report it so AWS can add workers.
CREATE FUNCTION app_waiting_reviews() RETURNS bigint
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
    AS $$ SELECT count(*) FROM agent_jobs $$;

REVOKE EXECUTE ON FUNCTION app_waiting_reviews FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app_waiting_reviews TO fraud_app;
