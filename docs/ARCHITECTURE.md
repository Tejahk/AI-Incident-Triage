# Architecture

## Repository boundaries

- **Private application.** [Compose](../compose.yaml) builds from backend/ and frontend/. The API, migrations, ingestion, detection and analysis workers share the backend image. Keep numbered SQL files in backend/app/migrations/ immutable. [Private deployment](DEPLOYMENT.md) adds service restrictions without changing the build contexts.
- **Browser workspace.** frontend/src/api/ contains health and operations clients. components/ holds adapters and colocated tests. workspace/ owns shared views and types. tests/ covers citation navigation, offline snapshots, live demo behavior and workspace flows.
- **Public demo.** frontend/demo/ builds independently. Only the explicit live build can use the pinned inference origin. The [Gemini service](LIVE_GEMINI_DEMO.md) runs from backend/app/public_demo/ and uses a separate quota ledger. Its quota.sql stays outside the private migration sequence.
- **Verification.** scripts/tests/ covers deployment and artifact helpers. loadtests/tests/ covers scheduling, benchmark gates and reconciliation against loadtests/sql/. Keep [performance evidence](../loadtests/README.md) and [evaluation evidence](../evaluation/README.md) at their existing paths. The portfolio export check compares them with frontend/src/data/.

## Application topology

```mermaid
flowchart LR
    C[Trusted collector] -->|Scoped bearer| W[Loopback Nginx]
    O[Private operator browser] -->|Scoped bearer| W
    W -->|Same-origin API| A[FastAPI replicas]
    W --> UI[React static app]
    A -->|Synchronous or durable admission| P[(PostgreSQL 17)]
    I[Ingestion worker] <--> P
    D[Incident detector] <--> P
    M[Analysis worker] <--> P
    M -->|Optional minimized evidence| L[Configured model provider]
    S[Static interactive demo] -->|Local deterministic adapter and archived reports| B[Public browser]
```

The optional TLS edge belongs to the trusted private network; public
portfolio hosting serves only the static, disconnected demo. Model credentials
exist only in the analysis worker. PostgreSQL, API and workers have no host
port publishing. The diagram omits administrative migration/backup paths.

## Verified workflow

```mermaid
sequenceDiagram
    participant C as Simulated collector
    participant A as FastAPI
    participant P as PostgreSQL
    participant W as Ingestion worker
    participant D as Detector
    participant M as Analysis worker
    participant O as Operator
    C->>A: POST async batch
    A->>P: Commit identities and queued job
    A-->>C: 202 receipt
    W->>P: Materialize records and outbox
    D->>P: Correlate scoped evidence and incident
    O->>A: Read incident, assign and start
    A->>P: Queue immutable minimized analysis
    M->>P: Claim and persist mock/model/abstention
    O->>A: Review with notes
    A->>P: Persist review
    O->>A: Explicit resolve
    A->>P: Audit resolution
```

No review automatically executes recovery or resolves an incident. Sequence
describes system transactions, not causal ordering of telemetry.

## Responsibilities

- `backend/app/main.py`: API application and router registration.
- `backend/app/api/`: HTTP contracts and status codes.
- `backend/app/core/`: settings and database connectivity.
- `backend/tests/`: isolated foundation tests and opt-in PostgreSQL integration.
- `frontend/src/api/health.ts`: API contract parsing; invalid responses fail closed.
- `frontend/src/App.tsx`: accessible system health interface with explicit status and retry.
- `frontend/src/styles.css`: responsive enterprise design and consistent typography, spacing and color.
- `compose.yaml`: local service wiring, database volume and health checks.

## Operational boundaries

- Liveness is independent of storage. Readiness executes a real `SELECT 1` with bounded connection and statement timeouts.
- Environment configuration is separate from code; secrets are excluded from Git and never returned by endpoints.
- Frontend requests use the same origin; no unrestricted cross-origin policy is required.
- Container processes run unprivileged; database and API ports are not published in Compose.
- The health interface presents current check results and their timestamp. API failure implies unknown database state rather than an invented diagnosis.
- Phase 3 adds origin-scoped operator credentials and workflows, without individual user accounts. Public deployment requires individual authentication, TLS, authorization, rate limiting, and further security review before exposing sensitive workflows.

## Phase 6 deployment boundary

The hardened private Compose overlay retains loopback-only publishing,
bounded process pools and persistent storage. Its restricted env generator
defaults to simulated-only mock mode, separate random credentials, no
provider key, and conservative queue limits. Cross-role or cross-origin
token reuse fails closed in both API roles. API paths prevent caching via
an unbuffered ASGI middleware. Nginx config adds restrictive CSP/security
headers, read timeouts and query-free access logs. Optional private TLS is a
template, not a verified public service. The public demo is a separate
static build with no API client, generated from the disposable smoke's
sanitized snapshot. See [deployment guide](DEPLOYMENT.md) for limitations
including shared role tokens, no individual SSO, no automated retention,
backups/restore drills or production capacity validation.

## Phase 2 telemetry pipeline

Collector or authorized test client -> bounded JSON and credential checks -> Pydantic
discriminated event schemas -> UTC and field normalization -> atomic PostgreSQL insertion.
The database uniqueness constraint scopes event IDs by origin and source; canonical
payload fingerprints distinguish retries from conflicts. A conflict rolls back the batch.
The one-shot Compose migration service applies ordered, checksummed SQL under a
transactional advisory lock. The API does not create or change schema at request time.

Real and simulated data share a table with separately authenticated, server-assigned
origin labels. Credential holders are trusted; the label is not an attestation of truth.
The native collector measures disk utilization and a live HTTP request, generating
a request log, metrics and a measured span. No sample telemetry is automatically generated.

## Scalable ingestion extension

PostgreSQL identity reservations are shared between both ingestion routes. The asynchronous
route commits reservations, a queue job and capacity accounting atomically. Independent
workers use transaction-scoped row locks with SKIP LOCKED for parallel batch materialization.
A savepoint protects against partial writes on failure; backoff and dead-letter retention are
durable. On successful processing only, capacity is released and the job payload cleared.
The worker is restartable without an in-memory lease or acknowledgment race.

API replicas share a PostgreSQL rate counter per origin and admission capacity; local
concurrency limits and bounded pools restrict each process. Pool size multiplied by API
and worker replicas plus health/migration/admin connections must fit the DB budget.
The single database and shared counter rows can bottleneck high-rate bursts; no claim
of 500,000 requests being supported until measured on adequate authorized infrastructure.

The worker claims up to eight jobs per transaction and bulk-materializes by origin; a failed group rolls back to a savepoint before per-job isolation. Admission checks deferred identity references before taking the hot capacity lock. Rejection headers and process-local origin counters distinguish overload paths; client-side k6 counters aggregate across API replicas.

Migration 003 moves normalized asynchronous reservation, fingerprint check, job
creation, deferred foreign-key check and guarded capacity accounting into one
invoker-rights PostgreSQL function. Its atomic single-statement transaction
commits before a 202 receipt, or rolls back fully on conflict/capacity denial.
The rate counter also uses an atomic single-statement transaction to release its
lock without an extra round trip. Connections are restored to transactional mode
before returning to the bounded pool. Request authentication, body limits,
per-process in-flight caps and rate-before-body behavior are unchanged.

## Phase 3 incident pipeline

Both ingestion paths materialize telemetry in PostgreSQL. Migration 004 adds
candidate detection via an AFTER INSERT trigger: eligible event IDs enter a durable
outbox in the same transaction as telemetry persistence. Deduplicated events do
not create duplicate jobs. The detector runs independently of the API and batch
ingestion workers, coordinating one correlation transaction at a time using an
advisory lock. The transaction links evidence, updates the incident and acknowledges
the detection job atomically; failures roll back correlation to a savepoint, then
retry or retain the dead job without discarding telemetry. This introduces
additional indexes and a candidate outbox write to the persistence path; Phase 3
capacity is not inferred from Phase 2 results. Large historical backfills and
detector throughput require capacity validation.

Incident uniqueness is scoped by origin and deterministic correlation key.
Trace correlation uses normalized trace IDs, and non-trace signals group by rule,
source/service and observed-time bucket. Evidence links use origin-constrained
foreign keys to stored telemetry. Workflow updates lock the incident row and
append audit entries in the same transaction. Timeline pagination is reverse
recording order; each evidence record retains its observation timestamp.

`app/api/operations.py` authenticates a separate operator token and bounds
concurrent requests and workflow payloads. `app/incidents/operations.py` uses
parameterized queries, origin filters, keyset pagination and a separate bounded
connection pool; queries inherit statement/lock timeouts. Telemetry payloads
are treated as untrusted data and rendered as text. The React operations
dashboard displays only scoped real database results and has explicit real versus
simulated labels, loading, error and empty states. The health interface remains
available. No individual user identity or production deployment is claimed.

## Phase 4 analysis boundary

An authenticated operator queues an origin-scoped incident analysis. Admission
snapshots the latest 20 linked evidence records, converts them to allowlisted
features with pseudonymized service identifiers, and stores the resulting JSON
in migration 005's `incident_analyses` table (migration 006 permits Gemini
only for simulated origin). Original telemetry remains in
PostgreSQL. Neither ingestion nor detection invokes a model. The database
enforces a single active analysis per incident; a nonwaiting advisory lock
serializes bounded admission. The worker claims pending jobs with SKIP LOCKED
and a fenced 90-second lease, releases storage before provider IO, then commits
the outcome. Expiration produces an explicit retained failure rather than
automatically repeating a potentially charged call. Analysis changes never
alter the incident status.

`app/analysis/evidence.py` implements data minimization, `schema.py` strict
validation and citation checks, `provider.py` the mock, OpenAI or Gemini adapter,
`storage.py` the durable analysis/review workflow and `worker.py` independent
processing. AI defaults to disabled; external real-data analysis requires
explicit configuration for OpenAI; Gemini is always simulated-only in API,
worker and database. No raw user-controlled instructions are sent:
log content becomes fixed recognized signal labels, other arbitrary strings are
omitted, and a fixed system instruction treats evidence as untrusted. The
provider has no tools and no access to operator credentials or recovery actions.
Only a validated output is returned; human review remains mandatory. Phase 5
hardening adds `diagnostics.py`: family-specific indicators require another
anomalous observation; repeated same-kind measurements/logs in one service and
generic failure symptoms alone do not establish a lead. For explicit database
or upstream indicators, cross-service failure context can inform investigation
but cannot establish a dependency or causal link. The new output policy
requires exact server-generated broad hypotheses, high uncertainty and paired
read-only recommendations with their evidence IDs. The provider ranks/selects
or abstains, never adds free-form causal or chronological claims. This reduces
coverage; fixed labels cannot prove causality or semantic grounding. Historical
reports and incident analyses retain their original outputs.

The UI distinguishes mock, validated model output, and no validated inference.
The inference worker persists actual provider-reported usage when present, the
requested/reported model, elapsed latency, attempts and failure codes. The
analysis API uses the existing scoped operator pool and four-request cap;
worker needs two additional DB connections. Account for them in capacity
planning. No throughput/cost or quality evaluation is claimed.


## Phase 5 evaluation boundary

`app/evaluation` runs the fixed synthetic corpus through the existing snapshot,
provider, and validator outside the incident database and API. Its strict
additional allowlist, immutable corpus hash, explicit free-tier opt-in, seven
sequential request slots and single-attempt limit prevent arbitrary telemetry
or unattended model load. No credential, answer label or operator note is sent
with evidence. Mock and genuine reports are distinct; automatic membership
and abstention metrics cannot prove semantic quality. A digest-bound explicit
human review supplies supported root-cause, citation, hallucination and
recommendation-safety metrics with denominators. It never alters incident review
or executes recovery. The targeted command guard is heuristic, not a substitute
for human review.


## Phase 7 shared workspace and simulator

```mermaid
flowchart LR
  OP[Simulated operator] -->|Bounded start or replay| API[Simulation API]
  API -->|Atomic run + admission| PG[(PostgreSQL durable queue)]
  PG --> WORK[Ingestion worker]
  WORK --> DET[Incident detector]
  DET --> INC[Evidence-linked incident]
  INC --> AI[Configured analysis + review]
  OP -->|Reset selected run| META[Run lifecycle metadata only]
  UI[Shared React workspace] -->|Authenticated client| API
  DEMO[Static demo entry] -->|In-memory adapter| UI
```

Migration 007 adds simulated-only run metadata, a shared mutation rate
counter, audit indexes and memory-utilization candidate detection. No raw
telemetry, incidents or reviews are deleted. The browser view reads actual
origin-scoped records. The graph's dashed links are reference relationships,
not discovered dependencies; sampled signals and shared trace co-occurrence
are evidence-derived, not proof of causation. Public static assets use the
same React workflow with ephemeral synthetic state and deterministic mock
analysis. The export script copies archived sanitized mock and CI benchmark
reports; genuine Gemini aggregates remain explicitly operator-reported.
