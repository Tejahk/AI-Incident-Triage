# Architecture

## Phase 1 topology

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
- Phase 1 has no user records, event schemas, models, authentication or AI services. Public deployment requires authentication, TLS, authorization, rate limiting, and further security review before exposing any sensitive workflows.

## Planned, not implemented

Future modules will separate telemetry ingestion, normalization, incident workflows, AI-assisted analysis and evaluation. These boundaries will be reviewed before each milestone. PostgreSQL migrations and data contracts belong to the phase introducing persistent application data.
