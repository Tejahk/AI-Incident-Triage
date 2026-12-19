# AI-Powered Log & Incident Triage Assistant

Independent project for live telemetry, incident triage assistance and evidence-based evaluation. Phase 1 establishes the application foundation only. No telemetry is ingested, no incidents are generated and no AI findings are claimed yet.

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

The Compose web port is bound to localhost. Only the web service is published; PostgreSQL and the API stay on the internal network. This is a local development foundation, not a public deployment.

## Local development without Docker

Requires Python 3.12, Node.js 24 and PostgreSQL 17. Provision a local PostgreSQL database and user, then copy each service's `.env.example` to `.env` in that service directory. Configure matching database credentials in `backend/.env`. Do not reuse production passwords.

Backend (from `backend/`):

```sh
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell instead: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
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

The integration test is skipped by default. With real PostgreSQL running and credentials configured, set `RUN_DB_INTEGRATION=1` (PowerShell: `$env:RUN_DB_INTEGRATION = "1"`) and run the same test command.

From `frontend/`:

```sh
npm ci
npm test
npm run build
```

GitHub Actions configuration is included for automated backend tests with PostgreSQL and frontend tests/build. See PROJECT_STATUS.md for locally verified results and limitations.

## Project documentation

- [Architecture](ARCHITECTURE.md)
- [Roadmap](ROADMAP.md)
- [Current status and handoff](PROJECT_STATUS.md)
- [Agent rules](AGENTS.md)
