# Architecture

## Application topology

```text
Browser
  |
  | HTTP / (local only)
  v
React + TypeScript static application
  | Nginx / Vite same-origin proxy, /api/*
  v
FastAPI
  | psycopg (authenticated connection; bounded timeouts)
  v
PostgreSQL 17 (named volume in Compose)
```

## Responsibilities

- `backend/app/main.py`: API application and router registration.
- `backend/app/api/`: HTTP contracts and status codes.
- `backend/app/core/`: settings and database connectivity.
- `backend/tests/`: isolated foundation tests and opt-in PostgreSQL integration.
- `frontend/src/health.ts`: API contract parsing; invalid responses fail closed.
- `frontend/src/App.tsx`: accessible system health interface with explicit status and retry.
- `frontend/src/styles.css`: responsive enterprise design and consistent typography, spacing and color.
- `compose.yaml`: local service wiring, database volume and health checks.

## Operational boundaries

- Liveness is independent of storage. Readiness executes a real `SELECT 1` with bounded connection and statement timeouts.
- Environment configuration is separate from code; secrets are excluded from Git and never returned by endpoints.
- Frontend requests use the same origin; no unrestricted cross-origin policy is required.
- Container processes run unprivileged; database and API ports are not published in Compose.
- The health interface presents current check results and their timestamp. API failure implies unknown database state rather than an invented diagnosis.
- Phase 2 has authenticated collector ingestion, but no user accounts, incident workflows or AI services. Public deployment requires authentication, TLS, authorization, rate limiting, and further security review before exposing any sensitive workflows.

## Planned, not implemented

Future modules will separate incident workflows, AI-assisted analysis and evaluation. These boundaries will be reviewed before each milestone.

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
