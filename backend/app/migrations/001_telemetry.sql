CREATE TABLE telemetry_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    origin text NOT NULL CHECK (origin IN ('real', 'simulated')),
    source text NOT NULL,
    event_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('log', 'metric', 'trace')),
    observed_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    payload jsonb NOT NULL,
    fingerprint text NOT NULL CHECK (length(fingerprint) = 64),
    UNIQUE (origin, source, event_id)
);
CREATE INDEX telemetry_events_observed_idx ON telemetry_events (observed_at DESC);
