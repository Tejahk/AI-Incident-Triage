-- Phase 7 browser gate: strictly for a disposable mock-only database.
-- Previous Phase 6 fixture may exist; count only simulator-linked records.
\set ON_ERROR_STOP on
WITH per_run AS (
    SELECT r.id, r.event_count, j.state,
        (SELECT count(*) FROM telemetry_identities t WHERE t.origin='simulated' AND t.job_id=r.job_id) AS reserved,
        (SELECT count(*) FROM telemetry_events t WHERE t.origin='simulated' AND telemetry_trace_key(t.payload)=r.trace_id) AS persisted
    FROM simulator_runs r JOIN ingestion_jobs j ON j.id=r.job_id AND j.origin='simulated'
)
SELECT count(*) AS runs, sum(event_count) AS accepted, sum(reserved) AS reserved,
       sum(persisted) AS persisted, count(*) FILTER (WHERE state<>'completed') AS unfinished
FROM per_run;

DO $$
BEGIN
    IF (SELECT count(*) FROM simulator_runs) <> 5
        OR (SELECT sum(event_count) FROM simulator_runs) <> 35
        OR EXISTS (SELECT 1 FROM simulator_runs r JOIN ingestion_jobs j ON j.id=r.job_id
           WHERE j.origin<>'simulated' OR j.state<>'completed'
              OR (SELECT count(*) FROM telemetry_identities t WHERE t.origin='simulated' AND t.job_id=r.job_id)<>r.event_count
              OR (SELECT count(*) FROM telemetry_events t WHERE t.origin='simulated' AND telemetry_trace_key(t.payload)=r.trace_id)<>r.event_count)
        OR (SELECT count(*) FROM simulator_runs WHERE reset_at IS NOT NULL) <> 1
        OR (SELECT count(*) FROM simulator_runs WHERE replay_of IS NOT NULL) <> 1
        OR EXISTS (SELECT 1 FROM ingestion_jobs WHERE state IN ('pending','dead'))
        OR EXISTS (SELECT 1 FROM detection_jobs)
        OR EXISTS (SELECT 1 FROM telemetry_events WHERE origin='real')
        OR NOT EXISTS (SELECT 1 FROM simulator_runs r JOIN incidents i ON i.origin='simulated'
           AND i.correlation_key='trace:'||r.trace_id
           JOIN incident_analyses a ON a.incident_id=i.id AND a.origin='simulated'
           WHERE i.status='resolved' AND a.review_status='accepted' AND a.inference_kind='mock')
    THEN RAISE EXCEPTION 'Phase 7 simulator SQL reconciliation failed'; END IF;
END $$;
