CREATE TABLE ingestion_jobs (
    id uuid PRIMARY KEY,
    origin text NOT NULL CHECK (origin IN ('real','simulated')),
    state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','completed','dead')),
    payload jsonb,
    event_count integer NOT NULL CHECK (event_count > 0),
    byte_count integer NOT NULL CHECK (byte_count > 0),
    attempts integer NOT NULL DEFAULT 0,
    available_at timestamptz NOT NULL DEFAULT now(),
    accepted_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    last_error text,
    CHECK ((state = 'completed' AND payload IS NULL) OR (state <> 'completed' AND payload IS NOT NULL))
);
CREATE INDEX ingestion_jobs_available ON ingestion_jobs (available_at, accepted_at) WHERE state = 'pending';
CREATE TABLE telemetry_identities (
    origin text NOT NULL CHECK (origin IN ('real','simulated')),
    source text NOT NULL,
    event_id uuid NOT NULL,
    fingerprint text NOT NULL,
    job_id uuid REFERENCES ingestion_jobs(id) DEFERRABLE INITIALLY DEFERRED,
    PRIMARY KEY (origin, source, event_id)
);
INSERT INTO telemetry_identities (origin, source, event_id, fingerprint)
SELECT origin, source, event_id, fingerprint FROM telemetry_events;
CREATE TABLE ingestion_capacity (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    jobs bigint NOT NULL DEFAULT 0 CHECK (jobs >= 0),
    events bigint NOT NULL DEFAULT 0 CHECK (events >= 0),
    bytes bigint NOT NULL DEFAULT 0 CHECK (bytes >= 0)
);
INSERT INTO ingestion_capacity VALUES (true, 0, 0, 0);
CREATE TABLE ingestion_rate (
    origin text PRIMARY KEY,
    window_start timestamptz NOT NULL,
    requests integer NOT NULL CHECK (requests >= 0)
);
