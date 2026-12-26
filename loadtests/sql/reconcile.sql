-- psql -v source='load-your-run-id' -f loadtests/sql/reconcile.sql
-- Dedicated test database only; compare this with ingest_new_events and acknowledgments.
SELECT count(*) AS durably_reserved,
       count(*) FILTER (WHERE e.id IS NOT NULL) AS materialized,
       count(*) FILTER (WHERE j.state='pending') AS pending,
       count(*) FILTER (WHERE j.state='dead') AS dead,
       count(*) FILTER (WHERE j.state='completed' AND e.id IS NULL) AS inconsistent
FROM telemetry_identities i
LEFT JOIN telemetry_events e USING (origin, source, event_id)
LEFT JOIN ingestion_jobs j ON j.id=i.job_id
WHERE i.origin='simulated' AND i.source=:'source';
