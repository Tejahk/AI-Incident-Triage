-- Simulator lifecycle metadata is separate from durable accepted telemetry.
CREATE TABLE simulator_runs (
    id uuid PRIMARY KEY,
    origin text NOT NULL DEFAULT 'simulated' CHECK (origin='simulated'),
    scenario text NOT NULL CHECK (scenario IN ('db_timeout','memory_pressure','service_cascade')),
    trace_id text NOT NULL UNIQUE CHECK (trace_id ~ '^[0-9a-f]{32}$' AND trace_id <> repeat('0',32)),
    job_id uuid NOT NULL UNIQUE REFERENCES ingestion_jobs(id),
    event_count integer NOT NULL CHECK (event_count BETWEEN 1 AND 12),
    replay_of uuid REFERENCES simulator_runs(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    reset_at timestamptz
);
-- Separate fixed-window request budget for all simulator mutations, including retries/reset.
CREATE TABLE simulator_rate (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    window_start timestamptz NOT NULL,
    requests integer NOT NULL CHECK (requests > 0)
);
CREATE INDEX simulator_runs_recent ON simulator_runs(created_at DESC,id DESC);
CREATE INDEX incident_audit_recent ON incident_timeline(origin,recorded_at DESC,id DESC) WHERE event_pk IS NULL;
CREATE INDEX analysis_review_recent ON incident_analyses(origin,reviewed_at DESC,id DESC) WHERE reviewed_at IS NOT NULL;

-- Support new memory utilization observations on the normal detector path.
-- Existing immutable migrations and data remain unchanged; no historical backfill.
CREATE OR REPLACE FUNCTION incident_candidate(p jsonb) RETURNS boolean LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT coalesce(telemetry_trace_key(p) IS NOT NULL
      OR (p->>'kind'='log' AND p->>'severity' IN ('ERROR','FATAL'))
      OR (p->>'kind'='metric' AND p->>'name' IN ('disk.used','http.probe.duration','memory.used'))
      OR p->>'kind'='trace', false)
$$;
