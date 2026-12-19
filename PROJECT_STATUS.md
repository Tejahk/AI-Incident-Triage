# Project Status

## Phase 1: Accepted

- Foundation checkpoint: `7cec4b8b11b523b1a2ac2a81df79e2362777aab1`; finalization: `313efd673024a2f48c1b82df93ea86c172c22861`.
- GitHub Actions run #1 (50471498011) passed. User confirmed Docker Compose, healthy API/PostgreSQL and desktop/400x689 mobile rendering.

## Phase 2: Accepted

- Checkpoint `0c2e8009baaa3d5e33aef695003c05b64acffbd9` matched remote main before scalability extension.
- 21/21 reported tests passed (15 backend, 2 collector, 4 frontend); original live PostgreSQL verification passed.
- GitHub Actions Foundation checks #2 (50476059010) independently verified successful.
- User confirmed Docker migration exit 0, API/database healthy, and real laptop collector response: origin real, 4 inserted, 0 duplicates.
- Secure log/metric/trace ingestion, normalization, deduplication, migrations and real collector accepted.

## Phase 2 extension: Scalable ingestion

**Status:** Implemented and locally verified. Docker/remote CI and large-scale k6 acceptance pending.

### Completed
- Preserved synchronous ingestion response and persistence. Added durable 202 async admission with shared event identity reservations, batch workers, job status and monitoring.
- PostgreSQL migration 002 backfills existing event identities; transactional worker processing with SKIP LOCKED, bounded retries, retained dead-letter payloads and operator replay.
- Bounded DB pools, per-process request admission, shared per-origin rate limits, queue job/event/byte limits, retryable overload responses, multi-replica Compose wiring.
- Authenticated origin-specific queue counts, throughput, latency and oldest-pending telemetry; global outstanding capacity. Client-side collector retries 429 without changing event IDs.
- k6 profiles for 100, 1,000, 10,000, 50,000 and 500,000 scheduled requests; authorization guard, simulated credential preflight, thresholds and SQL reconciliation.

### Verification (2026-12-19)
- 22/22 backend tests against PostgreSQL 17.12, 2/2 collector, 4/4 frontend: **28/28**.
- Verified populated Phase 2 schema upgrade preserves an existing simulated event and deduplicates its replay.
- TypeScript and production build passed; dependency check, Compose YAML and k6 JavaScript syntax checks passed.
- Latest controlled loopback Python smoke (not k6): two API processes, two worker processes, one PostgreSQL, eight client threads, shared per-origin rate limit configured 500/s. 200 simulated requests, 200 HTTP 202, 200 materialized via SQL, zero pending/dead and zero outstanding capacity at reconciliation.
- Measured submission time 0.6952 s, 287.7 requests/s, HTTP p50 25.9 ms, p95 50.0 ms, mean queue completion latency 164.9 ms. Reconciliation observed drain 0.0288 s after submission. This small sample is **not** a sustained capacity or production benchmark.

### Blockers and next steps
- Docker and k6 unavailable in this execution environment. Validate updated Compose migration, Nginx load balancing, scaled replicas and GitHub Actions after transfer/push.
- Run k6 profiles progressively only on a dedicated authorized deployment with adequate capacity. No 500,000-request result claimed. PostgreSQL, global rate/capacity rows, producer and worker resources can limit throughput.
- Queue durability depends on PostgreSQL durable storage/backup; dead jobs retain capacity until replay. Retention, quotas, per-collector identity, TLS/public access hardening and client-side durable spool remain future work.
- Local project commit is clean; transfer checkpoint and keep the existing database volume. Configure tokens and limits, run scaled Compose, confirm migration and worker health, then run small load smoke and SQL reconciliation.
- Phase 3 remains unstarted.
