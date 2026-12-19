# Project Status

## Phase 1: Accepted

- Foundation checkpoint: `7cec4b8b11b523b1a2ac2a81df79e2362777aab1`; finalization checkpoint: `313efd673024a2f48c1b82df93ea86c172c22861`.
- Remote `main` matched the finalization checkpoint before Phase 2. GitHub Actions Foundation checks run #1 (50471498011) completed successfully, independently verified.
- User confirmed Docker Compose running, API and PostgreSQL healthy, and desktop and 400x689 mobile rendering visually verified.
- Original foundation test results: 8 backend + 4 frontend passed, with real PostgreSQL integration and production build.

## Phase 2: Telemetry ingestion

**Status:** Implemented and locally verified, pending Docker/remote CI acceptance.

### Completed
- Bearer-authenticated ingestion of logs, metrics and traces with distinct server-assigned real/simulated origin labels; disabled by default without configured credentials.
- Bounded request and batch size, strict event schemas, UTC/severity/trace ID normalization, and atomic PostgreSQL persistence.
- Versioned, checksummed migrations; Compose migration service runs before API startup.
- Database uniqueness and canonical fingerprints deduplicate retries; conflicting IDs return 409 and roll back the batch.
- Native Python collector generates an actual HTTP probe log, disk usage and latency metrics, and measured HTTP span; loopback HTTP or trusted HTTPS only.
- Health API and UI preserved; UI scope text updated. Documentation and automated tests added.

### Verification (2026-12-19)
- Backend: 15/15 tests passed with real PostgreSQL 17.12, including migration replay, origin isolation, persistence, duplicate handling and conflict rollback.
- Collector: 2/2 tests passed, including actual HTTP probe and identical payload retry.
- Live collector -> FastAPI -> PostgreSQL: 4 real events inserted and verified by SQL (1 log, 2 metrics, 1 trace).
- Frontend: 4/4 tests passed; TypeScript and production Vite build passed.
- Compose and CI workflow YAML parsed; Git diff check passed.

### Blockers and limits
- Phase 2 Compose startup and updated GitHub Actions run are unverified in this environment; Docker is unavailable and local Git push authentication was previously unavailable. Phase 1 acceptance is not a Phase 2 runtime verification.
- Collector was tested on the execution environment; user's laptop delivery remains to be verified.
- Native JSON integration, not OTLP. No durable retry queue. Origin labels identify trusted credential type, not cryptographic evidence of the underlying observations.
- Local-only deployment; public exposure requires TLS, per-collector credentials, rate limits, retention/quotas and access control.
- No incident workflows, AI triage or evaluation implemented.

### Handoff
- Branch: `main`; use the Phase 2 milestone commit as the next checkpoint.
- Transfer/push the checkpoint, add distinct private telemetry tokens to the existing .env, run Docker Compose with the existing volume, check migration exit status and health, run the native collector, and verify CI.
- Phase 3 must not begin until explicitly requested.
