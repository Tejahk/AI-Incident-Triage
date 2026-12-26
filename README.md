# AI-Powered Log & Incident Triage Assistant

An independent incident operations system for authenticated logs, metrics
and traces, durable ingestion, cross-service correlation, evidence-grounded
AI assistance and human-reviewed incident workflows. Built with FastAPI,
PostgreSQL 17, React/TypeScript, and Docker Compose.

![Phase 7 command center with simulated telemetry](docs/screenshots/phase7/demo-command-desktop.png)

### Portfolio and quick navigation

- **[Public portfolio demo](https://tejahk.github.io/AI-Incident-Triage/):**
  explore synthetic incidents and citations without credentials. Requesting
  Gemini analysis uses shared quota. Local simulation and deterministic
  fallback remain available. The [published Gemini build](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50869049837)
  includes cold-start readiness checks. A successful Pages deployment does
  not establish current Render or database availability.
  Merging to main runs CI only. Manually publishing Pages from main would
  replace the live demo with an offline build. For live updates use the
  confirmed live release on `feature/live-gemini-demo` as described in the
  [deployment guide](docs/LIVE_GEMINI_DEMO.md).
- **Private application:** [deployment guide](docs/DEPLOYMENT.md) for the
  loopback-only hardened profile, credentials, TLS readiness and bounded smoke.
- **Architecture:** [system and data-flow diagrams](docs/ARCHITECTURE.md).
- **API:** [HTTP reference](docs/API.md).
- **Verification:** [workflow evidence, screenshots and historical benchmarks](docs/VERIFICATION.md).
- **Project status:** [milestones and limitations](PROJECT_STATUS.md),
  [roadmap](docs/ROADMAP.md).

### Verified scope

Phase 7 brings together a scenario simulator, evidence-linked service topology,
historical evaluation and benchmark comparisons, incident workflows, human
review and audit history. The private simulator routes seven correlated
synthetic records per scenario through the durable ingestion and detector
pipeline. Start, replay and non-destructive reset are restricted to simulated
operators. Public telemetry and incident workflows use local deterministic
fixtures, not private records. Optional scenario-only Gemini inference uses
sanitized server-generated evidence with a persistent shared quota; the stable
release remains offline.

The Phase 6 isolated HTTP smoke accepted and persisted 3/3 simulated
observations, deduplicated all three replays, correlated one incident,
completed mock analysis, recorded an automated human-review API fixture and
explicit resolution, and reconciled SQL with no outstanding/dead jobs or real
events. Actual application and static demo browser checks passed at
1440x900 and 400x689.

Previously verified hosted medium ingestion: 9,970/10,000 accepted and
persisted (99.7%), 499.40 requests/s, 8.67 ms p95, no accepted-event loss
in that bounded simulated INFO-log workload. Phase 5 model results and
non-independent AI-assisted grading are operator-reported on a small constrained
synthetic corpus. Neither establishes production capacity or universal
accuracy/safety. Phase 6 hosted Docker smoke and Phase 7 stable CI,
Pages publication and manual citation acceptance passed (operator reports).
See the [full evidence](docs/VERIFICATION.md) and [current project status](PROJECT_STATUS.md).

### Explore the product

| View | Purpose |
| --- | --- |
| Command Center | Origin-scoped incident register, bounded scenario runs, analysis and review |
| Live Telemetry | Paginated logs, metrics and traces, trace/source filters and refresh |
| Service Topology | Zoom, pan, select services, inspect sampled evidence and linked incidents |
| AI Evaluation & Benchmarks | Archived mock reports, operator-reported Gemini comparison and historical SQL-reconciled benchmarks |
| Audit History | Recent scoped workflow, reviews and simulated run activity |

[Topology screenshot](docs/screenshots/phase7/live-topology-desktop.png) ·
[Evaluation screenshot](docs/screenshots/phase7/demo-evaluation-desktop.png) ·
[Mobile screenshot](docs/screenshots/phase7/demo-command-mobile.png) ·
[Review screenshot](docs/screenshots/phase7/live-review-desktop.png).

The topology is a configured reference graph, not automatic dependency
discovery. State labels reflect the bounded evidence sample, not live
liveness or proven causal ordering. Unknown is shown without evidence.

## Repository layout

```text
backend/app/     API, workers, migrations, evaluation and isolated public_demo/
backend/tests/   Backend and PostgreSQL regression tests
frontend/src/    api/, components/, workspace/, data/ and tests/
frontend/demo/   Static portfolio entry and optional inference client
collector/       Telemetry client and tests
deploy/          Private Compose overlay, Caddy example and smoke SQL
scripts/         Deployment and artifact checks, with tests/ for helpers
loadtests/       Benchmark runners, sql/, tests/ and historical results/
evaluation/      Evaluation guide and retained results/
docs/            Architecture, operations, roadmap and screenshots
compose.yaml     Local service definitions
```

See the [module map](docs/ARCHITECTURE.md#repository-boundaries) and [Gemini deployment guide](docs/LIVE_GEMINI_DEMO.md). The default portfolio build stays offline.

## Run the foundation

Requirements: Docker Desktop or Docker Engine with Compose v2.

1. Copy `.env.example` to `.env` (PowerShell: `Copy-Item .env.example .env`).
2. Set `POSTGRES_PASSWORD` to a unique, randomly generated password. A blank password is rejected by Compose. Keep `.env` private.
3. From the repository root:

   ```sh
   docker compose up --build -d
   docker compose ps
   ```

4. Open http://127.0.0.1:8080. The page shows actual health responses, not simulated logs or metrics.
5. Stop with `docker compose down`. Database storage persists in a named volume; do not use `down -v` unless you intend to delete it.

The Compose web port is bound to localhost. Only the web service is published; PostgreSQL and the API stay on the internal network. This is a private development deployment, not a public service. For the hardened profile and public-safe static demo use the [deployment guide](docs/DEPLOYMENT.md).

## Local development without Docker

Requires Python 3.12, Node.js 24 and PostgreSQL 17. Provision a local PostgreSQL database and user, then copy each service's `.env.example` to `.env` in that service directory. Configure matching database credentials in `backend/.env`. Do not reuse production passwords.

Backend (from `backend/`):

```sh
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell instead: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m app.migrations
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Frontend (from `frontend/`, separate terminal):

```sh
npm ci
npm run dev
```

Open the URL printed by Vite (normally http://localhost:5173). Use `API_PROXY_TARGET` in `frontend/.env` if the API runs on another port.

## Health endpoints

| Endpoint | Purpose | Result |
| --- | --- | --- |
| GET /api/health/live | API process liveness | 200, `{"status":"ok"}` |
| GET /api/health | PostgreSQL readiness | 200 with connected database; 503 if unavailable |

API documentation is available at http://127.0.0.1:8000/docs when running the backend locally. Responses do not disclose credentials or internal connection errors.

## Verification

From `backend/` with the virtual environment active:

```sh
python -m unittest discover -s tests -v
```

Database integration tests are skipped by default. With real PostgreSQL running and credentials configured, set `RUN_DB_INTEGRATION=1` (PowerShell: `$env:RUN_DB_INTEGRATION = "1"`) and run the same test command.

From `frontend/`:

```sh
npm ci
npm test
npm run build
```

Run helper and benchmark regressions from the repository root with backend dependencies available.

```bash
python -m unittest discover -s scripts/tests -v
python -m unittest discover -s loadtests/tests -v
node --experimental-vm-modules --test loadtests/tests/test_ci_ingestion.mjs
python scripts/export_portfolio_results.py --check
```

The [SQL reconciliation test](loadtests/README.md) requires a separate disposable PostgreSQL database and explicit opt-in.

GitHub Actions configuration is included for automated backend tests with PostgreSQL and frontend tests/build. See PROJECT_STATUS.md for locally verified results and limitations.

## Project documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [Current status and handoff](PROJECT_STATUS.md)
- [Agent rules](AGENTS.md)

## Phase 2: authenticated telemetry

For an existing Compose installation, **keep the existing database volume**. Add two distinct random tokens (at least 32 characters each) to the root `.env`:

- `TELEMETRY_REAL_TOKEN`: trusted real collectors.
- `TELEMETRY_SIMULATED_TOKEN`: optional, for test/simulated data only.

Blank or short tokens disable their respective origin; equal nonempty tokens fail closed. Never commit these values. Run `docker compose up --build -d` to apply the migration via the one-shot `migrate` service before the API starts. In local development, run `python -m app.migrations` from `backend/` with the database configured before starting uvicorn. Migration failures prevent the Compose API startup; applied SQL files are immutable.

### Real collector

Run from the repository root on the machine being monitored, with Python 3.12 and the same real token securely set in the collector process environment (not on the command line):

```sh
python -m collector.collect --once
```

Omit `--once` to collect every 30 seconds. Use `--source my-host --disk-path .` to identify the collector and select a monitored filesystem. `--endpoint` defaults to the loopback ingestion API, and `--probe` defaults to its health endpoint. A remote endpoint must use HTTPS with a trusted certificate; the collector refuses redirects and does not forward ingestion credentials to the probe. It sends an actual HTTP observation log, disk usage percentage, HTTP latency metric and measured request span. This is a small native collector, not an OTLP receiver or a Windows Event Log agent. In-memory retries reuse IDs; durable offline buffering is not implemented.

### Ingestion contract

`POST /api/telemetry/ingest`, `Content-Type: application/json`, authenticated with `Authorization: Bearer <collector token>`. Maximum 100 events / 256 KiB per request. Example synthetic log (send only with the simulated token):

```json
{
  "events": [{
    "event_id": "eeaaaf27-2817-458c-9c72-4fa8f4abb373",
    "timestamp": "2026-12-19T10:00:00Z",
    "source": "test-host",
    "kind": "log",
    "severity": "warning",
    "message": "Synthetic fixture"
  }]
}
```

All events require UUID, offset-aware timestamp, source and kind. Optional `attributes` is a flat string map (24 entries, 512 characters per value). Metrics require `name`, `unit`, finite numeric `value`; traces require nonzero hexadecimal `trace_id` (32 chars), `span_id` (16 chars), `operation`, nonnegative `duration_ms` and `status` (`ok` or `error`). Logs require message and severity. UTC timestamps, normalized severity and trace IDs are stored in PostgreSQL.

The server derives `origin` from the credential, not the body. It trusts authorized collectors to report accurately; the label is not independent proof of origin. The response is `{"origin":"simulated","inserted":1,"duplicates":0}` for the example on its first delivery. A normalized replay is a duplicate; a changed payload with the same origin/source/event ID is HTTP 409 and rolls back the batch. Other origins are isolated. Malformed requests return 422, oversize requests 413, missing/invalid credentials 401, and unavailable storage 503.

Local development only; do not ingest secrets or personal data. Public deployment still needs HTTPS, per-collector identity/rotation, rate limits, storage quotas, retention and access control.

Collector tests from root: `python -m unittest collector.test_collect -v`. Backend integration tests exercise migrations and persistence using the same `RUN_DB_INTEGRATION=1` instructions above. Use a dedicated test database.

## Phase 2 scalability extension

The existing synchronous endpoint keeps its 200 response and persistence semantics.
For durable asynchronous ingestion, send the same authenticated batch to
`POST /api/telemetry/ingest/async`. A 202 response means the transaction containing
identity reservations and queue payload committed, not that events are already materialized.
The receipt contains `origin`, `queued`, `duplicates`, and `job_ids` (existing job IDs
included for replays; already-materialized synchronous duplicates may have none).
Both paths share event identities. A change to a reserved ID returns 409 with no partial
admission. Retries reuse original IDs and payload, including after a lost response.

Authenticated `GET /api/telemetry/jobs/{job_id}` shows pending, completed or dead status
for the credential's origin. `GET /api/telemetry/monitor` reports origin, pending/dead/completed
counts, completed events in the last 60 seconds, rolling-window throughput, mean end-to-end
completion latency, oldest pending age and global outstanding job/event/byte capacity.
Metrics are for queued ingestion; completed events count processed job events, including ones
already materialized by a synchronous retry. No fabricated or extrapolated throughput figures.

The queue is PostgreSQL-backed: workers lock up to eight jobs with SKIP LOCKED, bulk-write by origin
and mark completion in one transaction. Failed groups are rolled back and isolated by job. If a process dies, PostgreSQL rolls back and releases
the batch. Failed batches retry with bounded backoff, then remain durably dead-lettered.
A dead job retains its payload **and capacity reservation** until successful replay. Inspect status
and investigate failures, then use `docker compose exec worker python -m app.telemetry.worker --requeue JOB_UUID`.
Do not delete the queue/volume or unresolved jobs. Database durability and disaster recovery
still depend on PostgreSQL durable storage and backups.

Existing deployments: keep the original volume and tokens; optionally copy new settings
from .env.example, then run `docker compose up --build -d --scale api=2 --scale worker=2`.
The migration service backfills identities from existing events before new replicas start.
Nginx resolves Docker DNS for API replicas. Each API/worker has a bounded connection pool;
size total pools (replicas times DB_POOL_SIZE) below PostgreSQL max_connections with
headroom. Rate limits are shared per credential origin via PostgreSQL fixed one-second windows.
Per-process in-flight requests, body size/read deadline, connection pool waiting and queue
job/event/byte capacity are bounded. 429 and 503 are retryable (Retry-After: 1 when generated
by ingestion); exponential backoff and identical IDs are required. The server queue is durable;
the native collector still has no disk-backed client-side spool before successful acceptance.

See [load test procedure](loadtests/README.md) for authorized progressive k6 profiles and
SQL reconciliation. The 500,000-request target remains unverified.

Migration 003 consolidates async admission into an atomic database function; deploy through the usual migration service before starting the updated APIs. No changes to queue/rate or concurrency defaults. See the [bounded HTTP concurrency diagnostic](loadtests/README.md) for measured comparisons and the next laptop retest.

## Phase 3 incident operations

Keep the existing database volume. Add two distinct, randomly generated operator
tokens of at least 32 characters to the private `.env`: `OPS_REAL_TOKEN` and
`OPS_SIMULATED_TOKEN`. They must also differ from every collector token.
Run `docker compose up --build -d --scale api=2 --scale worker=2` to apply migration
004 and start the independent detector. Visit the web UI, choose **Incidents** or
**Telemetry**, and enter the operator token for the appropriate origin. Tokens are
held only in page memory, never stored in browser storage. Sign out to clear the
session. Without Docker, run `python -m app.incidents.worker` and
`python -m app.telemetry.worker` in separate backend terminals with the same DB
settings.

Detection rules use normalized, persisted records:

| Signal | Severity |
| --- | --- |
| ERROR / FATAL log | High / critical |
| Failed trace span | High |
| Trace duration >= 1000 ms | Medium |
| disk.used >= 90 percent | High |
| http.probe.duration >= 1000 ms | Medium |

A valid nonzero trace ID (top-level trace ID, or `attributes.trace_id` on a log or
metric) links records across sources **within the same authenticated origin**. A
trace incident is created only by an anomalous signal, then populated with up to
100 recent matching historical events and each subsequent processed trace event.
For signals without a trace ID, the grouping key is rule, five-minute observed-time
bucket, source and service name. Repeated signals update the same incident and can
escalate severity; resolved status is not automatically reopened. Historical
evidence beyond the lookback is searchable by trace ID. An independent detector
drains the transactional outbox for both sync and async ingestion; migration 004
also queues matching historical records. Detector failures retry five times and
remain durably dead-lettered. After investigating, replay using
`docker compose exec detector python -m app.incidents.worker --requeue EVENT_PK`.

All operational APIs require the separate scoped bearer token:

| Endpoint | Purpose and parameters |
| --- | --- |
| GET /api/ops/session | Current credential origin |
| GET /api/ops/summary | Incident counts, last 24h telemetry and detector pending/dead counts |
| GET /api/ops/telemetry | Filters: kind, source, q (literal payload substring), trace_id |
| GET /api/ops/incidents | Filters: status, severity |
| GET /api/ops/incidents/{id} | Incident and evidence counts |
| GET /api/ops/incidents/{id}/timeline | Evidence payloads and workflow audit; optional event_id selects an exact linked telemetry record |
| POST /api/ops/incidents/{id}/workflow | assign + assignee; start; resolve + resolution; reopen; set_severity + severity |

List endpoints take `limit` (1-100, default 25) and optional `before` cursor;
use the returned `next_cursor` for the next page. Analysis citations open the
exact incident-linked event in an expanded, highlighted evidence view without
changing timeline pagination. An unavailable record is reported explicitly.
The public demo uses the same interaction on its deterministic synthetic
records without network access. Workflow starts only after
assignment, resolves in-progress incidents with mandatory notes, and allows
explicit reopening. Changes are transactionally audited. Actor identifies the
operator credential scope, not an individual user; individual authentication/RBAC,
TLS and public deployment hardening remain outstanding. No client-supplied origin
is trusted. Operator queries use their own pool (two connections per API replica)
and a four-request in-flight limit. Budget these and the two detector connections
alongside existing API/worker pools. Detector backlog and search cost should be
monitored; Phase 2 burst throughput has not been remeasured with the detector enabled.

## Phase 4: evidence-grounded AI analysis

Analysis is disabled by default. Configure the private root `.env` and rebuild
with `docker compose up --build -d` (preserve existing replica counts and volume).
Migration 005 adds the analysis queue and review history; migration 006 adds
Gemini with a database-enforced simulated-origin constraint; the `analysis` service
runs the independent worker. For local non-Docker use, run
`python -m app.analysis.worker` in a separate backend terminal.

| Setting | Purpose |
| --- | --- |
| AI_PROVIDER | disabled (default), mock (deterministic demonstration), openai, or gemini (simulated-only external inference) |
| AI_MODEL | Configurable OpenAI model supporting strict JSON-schema Chat Completions; default gpt-4.1-mini |
| AI_API_KEY | Provider API key; keep private, supplied only to the Compose analysis worker |
| AI_GEMINI_MODEL | gemini-3.5-flash-lite (default), or gemini-2.5-flash-lite (legacy access only) |
| AI_GEMINI_API_KEY | Gemini API key; private, supplied only to the Compose analysis worker |
| AI_ALLOW_REAL | false by default; explicit opt-in for OpenAI only; Gemini always denies real origin |
| AI_TIMEOUT_SECONDS | Total deadline per provider attempt, default 15, range 1-20 seconds |

Open the incident register using an operator token, select an incident, open
**Incident analysis**, and request analysis. Mock mode makes no external calls,
does not measure provider tokens, and is visibly labeled. For a demonstration
with useful evidence, use the simulated collector credential and an incident with
a family-specific diagnostic record and a separate anomalous observation, such as
a database timeout log and an error trace. Multiple generic timeout/error traces
or a single error log can trigger incident detection but require analysis abstention. Review the original evidence and
submit explicit accept or reject notes; review neither resolves the incident nor
runs any action. Earlier analyses remain in paginated history.

For OpenAI inference use `AI_PROVIDER=openai`, a compatible model, and a valid
API key obtained from the provider. No credential should be pasted into the UI or
chat. Only simulated-origin requests can use the external provider by default.
Before enabling real-origin inference, obtain authorization for external processing
and review the provider's data handling terms. OpenAI requests use a fixed HTTPS
endpoint with no redirects, tools, raw telemetry, or operator notes; `store:false`
is requested but does not guarantee zero provider-side retention.


### Gemini free-tier verification

Google's [pricing](https://ai.google.dev/gemini-api/docs/pricing),
[structured output](https://ai.google.dev/gemini-api/docs/structured-output),
[REST API](https://ai.google.dev/api/generate-content) and
[model documentation](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite)
were checked on 2026-12-20. Gemini 3.5 Flash-Lite lists free-tier input/output
and structured-output support. The 2.5 Flash-Lite model also lists free pricing,
but Google limits its access to prior active users. Availability and limits
depend on the project, region and current provider policy. Free-tier content
may be used to improve Google's products; never send actual incidents, personal
data or sensitive telemetry to Gemini, even under a simulated credential.

1. Create a dedicated Google AI Studio API key in a project with **billing
   disabled** and confirm free-tier model access. Do not activate billing.
2. Edit the existing git-ignored root `.env` privately (do not overwrite other
   credentials, paste keys into chat/UI, or commit the file). Configure:

   ```dotenv
   AI_PROVIDER=gemini
   AI_GEMINI_MODEL=gemini-3.5-flash-lite
   AI_GEMINI_API_KEY=
   AI_ALLOW_REAL=false
   ```

   Fill the empty key locally. The adapter cannot verify the billing tier from
   the API key; the operator must verify it before starting. No automatic paid
   model or provider fallback is implemented.
3. Run `docker compose up --build -d --scale api=2 --scale worker=2` and
   `docker compose ps -a`; confirm migration 006 and analysis worker startup.
   Use the existing simulated operator token and a wholly synthetic correlated
   incident with two distinct diagnostic observations. Request one analysis.
4. Verify provider Gemini, model version, cited event IDs, uncertainty,
   latency, provider token counts when available, and explicit human review.
   If quota is exhausted (HTTP 429), the worker records a failure without retry
   or fallback. Do not enable billing or increase load to work around limits.
   Restore `AI_PROVIDER=mock` or `disabled` when finished and recreate the services.

Gemini uses a fixed HTTPS generateContent endpoint, API key header, no tools
or redirects, JSON MIME type and the shared schema's supported subset. All
responses still undergo full local validation, including unsupported string
length constraints, evidence citations and secret rejection. Input/output
token fields record reported prompt/candidate counts, not a billing estimate
or internal thinking-token total. Genuine inference remains pending until a
successful authorized free-tier test; automated tests use stubbed transport.

Evidence is minimized to at most 20 recent incident-linked records. Only stable
database event IDs, per-snapshot pseudonyms, normalized log severity and
allowlisted signal labels, trace status/duration, and supported metric values
leave storage. Raw log messages, service/source names, trace IDs, arbitrary
attributes, operations and notes are omitted. Redaction is intentionally lossy;
that can reduce analysis quality. Avoid collecting secrets or personal data in
the first place. A conservative local diagnostic gate requires a recognized
problem family and corroborating anomalous context. Generic traces, slow probes,
and generic timeout signals alone cannot establish a root-cause lead. The
snapshot contains no timestamps or dependency topology. Mock and model outputs
are now restricted to server-generated broad diagnostic leads, high uncertainty,
specific paired citations and read-only diagnostic recommendations; models may
rank/select up to three of these or abstain. Unsupported prose, diagnoses,
causal chains, chronology or changed citations fail closed. Errors are retained
as failures, not relabeled as successful abstentions. This deliberately limits
diagnostic coverage; neither indicator matching nor citation membership proves
semantic support or causality. Human review remains mandatory; no output is
executed, and no AI accuracy or production security guarantee is asserted.

| Operator endpoint | Purpose |
| --- | --- |
| POST /api/ops/incidents/{id}/analyses | Queue or return existing active analysis (202) |
| GET /api/ops/incidents/{id}/analyses | History, optional limit/before cursor and availability |
| POST /api/ops/incidents/{id}/analyses/{analysis_id}/review | decision accepted/rejected and mandatory notes |

Analysis jobs are scoped by the same operator credential origin as incidents.
One active job per incident, 20 outstanding globally and 10 admissions/minute per
origin bound analysis work across API replicas. A standalone worker uses a
separate DB pool; no DB connection is held during model inference. At most two
provider attempts are made for timeout/transport/retryable HTTP failures.
Invalid output, refusal or incomplete output is a retained failure, not a
fallback diagnosis. Expired worker leases are retained as failures; a human
can request a new analysis. Provider metadata and reported input/output tokens
are saved when available; latency covers the worker's provider attempts and retry
delay, not queue waiting. Unknown token usage (including failed attempts) is
never estimated, and mock/local abstention has no provider token count.

A genuine simulated Gemini run was previously accepted by the user on Windows.
Automated tests use deterministic mock mode and stubbed HTTP transport.

## Phase 5: incident analysis evaluation

The fixed 12-case synthetic corpus, bounded Gemini runner, structured reports
and human semantic review rubric are documented in [evaluation/README.md](evaluation/README.md).
The checked-in deterministic baseline is mock-only. Genuine corpus evaluation
and human grading require an authorized free-tier key; no accuracy claim is
made before completed evaluation. Phase 6 remains unstarted.
