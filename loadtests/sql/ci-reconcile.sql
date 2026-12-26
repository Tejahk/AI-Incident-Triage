-- One consistent snapshot, scoped to the unique simulated run source.
WITH reservations AS (
    SELECT i.event_id, j.state, e.id AS materialized
    FROM telemetry_identities i
    LEFT JOIN telemetry_events e USING (origin, source, event_id)
    LEFT JOIN ingestion_jobs j ON j.id=i.job_id
    WHERE i.origin='simulated' AND i.source=:'source'
), events AS (
    SELECT event_id FROM telemetry_events
    WHERE origin='simulated' AND source=:'source'
)
SELECT jsonb_build_object(
    'reserved_ids', (SELECT coalesce(jsonb_agg(event_id ORDER BY event_id), '[]'::jsonb) FROM reservations),
    'materialized_ids', (SELECT coalesce(jsonb_agg(event_id ORDER BY event_id), '[]'::jsonb) FROM events),
    'pending', (SELECT count(*) FROM reservations WHERE state='pending'),
    'dead', (SELECT count(*) FROM reservations WHERE state='dead'),
    'inconsistent', (SELECT count(*) FROM reservations WHERE state IS DISTINCT FROM 'completed' OR materialized IS NULL),
    'global_pending_jobs', (SELECT count(*) FROM ingestion_jobs WHERE state='pending'),
    'global_dead_jobs', (SELECT count(*) FROM ingestion_jobs WHERE state='dead'),
    'capacity_jobs', (SELECT jobs FROM ingestion_capacity WHERE singleton),
    'capacity_events', (SELECT events FROM ingestion_capacity WHERE singleton),
    'capacity_bytes', (SELECT bytes FROM ingestion_capacity WHERE singleton),
    'detection_pending', (SELECT count(*) FROM detection_jobs WHERE NOT dead),
    'detection_dead', (SELECT count(*) FROM detection_jobs WHERE dead),
    'real_events', (SELECT count(*) FROM telemetry_events WHERE origin='real'),
    'analysis_jobs', (SELECT count(*) FROM incident_analyses)
);
