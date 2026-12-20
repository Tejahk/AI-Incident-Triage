-- Run only against a fresh disposable Phase 6 smoke database.
DO $$
BEGIN
    IF (SELECT count(*) FROM telemetry_events WHERE origin='simulated') <> 3 OR
       (SELECT count(*) FROM telemetry_identities WHERE origin='simulated') <> 3 OR
       (SELECT count(*) FROM ingestion_jobs WHERE state='completed') <> 1 OR
       EXISTS (SELECT 1 FROM ingestion_jobs WHERE state <> 'completed') OR
       EXISTS (SELECT 1 FROM ingestion_capacity WHERE jobs<>0 OR events<>0 OR bytes<>0) OR
       EXISTS (SELECT 1 FROM detection_jobs) OR
       (SELECT count(*) FROM incidents WHERE origin='simulated' AND status='resolved') <> 1 OR
       (SELECT count(*) FROM incident_analyses WHERE origin='simulated' AND review_status='accepted'
         AND inference_kind='mock' AND provider_attempts=0) <> 1 OR
       EXISTS (SELECT 1 FROM telemetry_events WHERE origin='real') THEN
       RAISE EXCEPTION 'Smoke reconciliation failed';
    END IF;
END $$;
SELECT 'PASS: 3 identities and persisted events, 1 completed job and resolved incident, 1 accepted mock review, no outstanding or real events' AS reconciliation;
