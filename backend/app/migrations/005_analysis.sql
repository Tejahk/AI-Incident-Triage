CREATE TABLE incident_analyses (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    origin text NOT NULL,
    incident_id bigint NOT NULL,
    provider text NOT NULL CHECK (provider IN ('mock','openai')),
    requested_model text NOT NULL,
    model text,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','running','completed','abstained','failed')),
    inference_kind text NOT NULL DEFAULT 'none' CHECK (inference_kind IN ('none','mock','model')),
    evidence jsonb NOT NULL CHECK (jsonb_typeof(evidence)='array'),
    result jsonb,
    error_code text,
    attempts int NOT NULL DEFAULT 0,
    provider_attempts int NOT NULL DEFAULT 0,
    lease_until timestamptz,
    latency_ms int CHECK (latency_ms>=0),
    input_tokens int CHECK (input_tokens>=0),
    output_tokens int CHECK (output_tokens>=0),
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    review_status text NOT NULL DEFAULT 'pending' CHECK (review_status IN ('pending','accepted','rejected')),
    review_notes text,
    reviewed_at timestamptz,
    reviewer text,
    FOREIGN KEY(origin,incident_id) REFERENCES incidents(origin,id),
    CHECK ((status IN ('completed','abstained')) = (result IS NOT NULL)),
    CHECK ((status='running') = (lease_until IS NOT NULL)),
    CHECK ((review_status='pending') = (reviewed_at IS NULL))
);
CREATE UNIQUE INDEX incident_analysis_active_idx ON incident_analyses(origin,incident_id) WHERE status IN ('pending','running');
CREATE INDEX incident_analysis_history_idx ON incident_analyses(origin,incident_id,id DESC);
CREATE INDEX incident_analysis_queue_idx ON incident_analyses(id) WHERE status IN ('pending','running');
CREATE INDEX incident_analysis_rate_idx ON incident_analyses(origin,created_at);
