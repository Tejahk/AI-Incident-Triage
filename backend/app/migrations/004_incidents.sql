CREATE FUNCTION telemetry_trace_key(p jsonb) RETURNS text
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT CASE WHEN v ~ '^[0-9a-f]{32}$' AND v <> repeat('0',32) THEN v END
    FROM (SELECT lower(coalesce(p->>'trace_id', p->'attributes'->>'trace_id')) AS v) s
$$;
CREATE UNIQUE INDEX telemetry_origin_id_idx ON telemetry_events(origin,id);
CREATE INDEX telemetry_origin_kind_id_idx ON telemetry_events(origin,kind,id DESC);
CREATE INDEX telemetry_origin_source_id_idx ON telemetry_events(origin,source,id DESC);
CREATE INDEX telemetry_origin_trace_idx ON telemetry_events(origin,telemetry_trace_key(payload),id DESC)
    WHERE telemetry_trace_key(payload) IS NOT NULL;
CREATE INDEX telemetry_origin_received_idx ON telemetry_events(origin,received_at);

CREATE TABLE incidents (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    origin text NOT NULL CHECK (origin IN ('real','simulated')),
    correlation_key text NOT NULL,
    rule text NOT NULL,
    title text NOT NULL,
    severity smallint NOT NULL CHECK (severity BETWEEN 1 AND 4),
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','resolved')),
    assignee text,
    resolution text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    first_seen timestamptz NOT NULL,
    last_seen timestamptz NOT NULL,
    resolved_at timestamptz,
    UNIQUE(origin,correlation_key),
    UNIQUE(origin,id),
    CHECK ((status='resolved') = (resolved_at IS NOT NULL)),
    CHECK (status<>'resolved' OR resolution IS NOT NULL),
    CHECK (status<>'in_progress' OR assignee IS NOT NULL)
);
CREATE INDEX incidents_origin_id_idx ON incidents(origin,id DESC);
CREATE TABLE incident_timeline (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    origin text NOT NULL,
    incident_id bigint NOT NULL,
    event_pk bigint,
    action text NOT NULL CHECK (action IN ('evidence','assigned','in_progress','resolved','reopened','severity_changed')),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    details jsonb NOT NULL DEFAULT '{}',
    FOREIGN KEY(origin,incident_id) REFERENCES incidents(origin,id),
    FOREIGN KEY(origin,event_pk) REFERENCES telemetry_events(origin,id),
    CHECK ((action='evidence') = (event_pk IS NOT NULL))
);
CREATE UNIQUE INDEX incident_evidence_once ON incident_timeline(incident_id,event_pk) WHERE event_pk IS NOT NULL;
CREATE INDEX incident_timeline_page_idx ON incident_timeline(incident_id,id DESC);

-- Minimal transactional outbox for signals and possible trace evidence.
CREATE TABLE detection_jobs (
    event_pk bigint PRIMARY KEY REFERENCES telemetry_events(id),
    attempts int NOT NULL DEFAULT 0,
    available_at timestamptz NOT NULL DEFAULT now(),
    dead boolean NOT NULL DEFAULT false
);
CREATE INDEX detection_available_idx ON detection_jobs(available_at,event_pk) WHERE NOT dead;
CREATE FUNCTION incident_candidate(p jsonb) RETURNS boolean LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT coalesce(telemetry_trace_key(p) IS NOT NULL
      OR (p->>'kind'='log' AND p->>'severity' IN ('ERROR','FATAL'))
      OR (p->>'kind'='metric' AND p->>'name' IN ('disk.used','http.probe.duration'))
      OR p->>'kind'='trace', false)
$$;
CREATE FUNCTION queue_incident_detection() RETURNS trigger LANGUAGE plpgsql
SET search_path TO pg_catalog, public AS $$
BEGIN
    IF incident_candidate(NEW.payload) THEN
        INSERT INTO detection_jobs(event_pk) VALUES (NEW.id) ON CONFLICT DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER telemetry_detection_outbox AFTER INSERT ON telemetry_events
FOR EACH ROW EXECUTE FUNCTION queue_incident_detection();
INSERT INTO detection_jobs(event_pk)
SELECT id FROM telemetry_events WHERE incident_candidate(payload)
ON CONFLICT DO NOTHING;
