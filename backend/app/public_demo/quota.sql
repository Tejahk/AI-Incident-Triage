-- Install once in a dedicated database, with the owner connection.
-- Never reset this state on restart, deploy, or key rotation.
CREATE SCHEMA demo_quota;
REVOKE ALL ON SCHEMA demo_quota FROM PUBLIC;
CREATE TABLE demo_quota.admissions (
    admitted_at timestamptz PRIMARY KEY
);
REVOKE ALL ON demo_quota.admissions FROM PUBLIC;

CREATE FUNCTION demo_quota.reserve() RETURNS text
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, demo_quota
AS $$
DECLARE
    now_at timestamptz;
BEGIN
    -- Serialize admission even across service instances and direct function calls.
    IF NOT pg_try_advisory_xact_lock(746812071) THEN RETURN 'busy'; END IF;
    now_at := clock_timestamp();
    DELETE FROM demo_quota.admissions WHERE admitted_at <= now_at - interval '24 hours';
    IF (SELECT count(*) FROM demo_quota.admissions) >= 5 THEN
        RETURN 'quota_exhausted';
    END IF;
    IF EXISTS (SELECT 1 FROM demo_quota.admissions
               WHERE admitted_at > now_at - interval '60 seconds') THEN
        RETURN 'rate_limited';
    END IF;
    INSERT INTO demo_quota.admissions VALUES (now_at);
    RETURN 'allowed';
END
$$;
REVOKE ALL ON FUNCTION demo_quota.reserve() FROM PUBLIC;
-- Owner must grant USAGE on schema and EXECUTE on reserve() only to the runtime role.
