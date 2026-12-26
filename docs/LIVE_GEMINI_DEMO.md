# Experimental public Gemini demo

**Status:** the opt-in GitHub Pages demo was successfully published from
`547c0a8` and genuine browser-to-Gemini inference verified by the operator.
This feature-only checkpoint prepares a cold-start readiness and provider
observability update; it has not been deployed. Stable main and
`phase7-stable` remain at `86f77caa8ddcf6a3d77e8f97f14f0cc57eee6920` for
immediate offline rollback.

## Verified hosted backend (operator report, 2026-12-21)

- Singapore Render Free service: `https://ai-incident-triage-gemini.onrender.com`.
  Dedicated Neon Free database and dedicated Gemini Free-tier project, no
  billing. All hosted diagnostic stages passed after configuring
  `SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt` in Render. The previous
  TLS trust issue is resolved according to the operator; retain enforced
  `sslmode=verify-full`, `sslrootcert=system`, `channel_binding=require` and
  direct connection. Do not use a weaker TLS mode or disable channel binding.
- Two genuine Gemini 3.5 Flash-Lite HTTP 200 responses using predefined
  simulated evidence: latency 9,399 ms and 2,321 ms; reported token usage
  493 input / 198 output; one provider attempt per successful request.
  Token counts are the supplied observation, not an aggregate or inferred
  per-request distribution. These are isolated samples, not an SLA or
  accuracy benchmark. No further inference was requested in this checkpoint.
- Persistent quota survived redeployment; immediate follow-up returned
  HTTP 429 `rate_limited`; Neon owner reconciled exactly two reservations.
  Keep the same intact ledger and limits (5 admissions per rolling 24h,
  1 per minute); do not reset, increase or refund quota.
- New non-consuming HTTPS OPTIONS checks: `https://tejahk.github.io` received
  HTTP 200 with exact `Access-Control-Allow-Origin` and POST allowed;
  `https://untrusted.example` received HTTP 400 and no allow-origin header.
  Neither response allowed credentials. No live POST, reservation, provider
  request, deployment or account change was made by the coding agent.


## Public browser acceptance and observed issues (operator report, 2026-12-21)

- Pages publication succeeded. Genuine `db_timeout` browser analysis used
  `gemini-3.5-flash-lite`: **1,871 ms**, 493 input / 198 output tokens,
  one provider attempt and seven evidence records. This is one reported
  browser sample, not a latency SLA or independent semantic evaluation.
- On a cold Render Free instance, the inference preflight returned HTTP 502
  with `x-render-routing: no-deploy` and failed CORS. An operator manual GET
  woke the service; OPTIONS then returned HTTP 200 with correct CORS and
  the genuine browser response succeeded. This preceded the new readiness
  implementation; actual hosted cold-start behavior of the update is pending.
- `memory_pressure` returned `provider_unavailable` and the browser displayed
  deterministic fallback. The operator observed four total reservations in
  Neon, including the failed attempt; no corresponding provider diagnostic
  was visible. The exact provider failure is **unconfirmed**, not fixed or
  attributed to a specific provider status. Never refund that reservation.
  This checkpoint does not consume any additional genuine quota.


## Hosting feasibility (official documentation checked 2026-12-21)

| Service | Documented free scope | Decision |
| --- | --- | --- |
| [Render Free web services](https://render.com/docs/free) | Managed TLS, 750 free instance hours per workspace/month, idle spin-down after 15 minutes; wake can take about one minute. Ephemeral filesystem; free Render Postgres expires after 30 days. Bandwidth/build overages are billed if a payment method is added; without one, service/builds are suspended instead. | Dedicated payment-method-free workspace, one Free Python web service, no disk, no keepalive. Do not use Render's temporary database or a paid plan. |
| [Neon Free](https://neon.com/docs/introduction/plans) | $0/month, 100 CU-hours, 1 GB PostgreSQL storage and 5 GB network transfer per project/month; free compute suspends at quota, data is not deleted. | Separate quota-only project and direct TLS connection. No main database, paid upgrade, AI Gateway or browser Data API. |
| [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.5-flash-lite) | Standard `gemini-3.5-flash-lite` input/output free of charge on the Free tier. Free-tier content may be used to improve Google's products. | Existing fixed Gemini adapter, sanitized fixture evidence only. Never enable billing, tools, grounding, or paid tiers. |
| [Model capabilities](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite) and [structured outputs](https://ai.google.dev/gemini-api/docs/structured-output) | Model supports structured outputs; only a subset of JSON Schema is enforced by the provider. | Retain local strict schema, citation and diagnostic-option validation. |
| [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits), [regions](https://ai.google.dev/gemini-api/docs/available-regions), [Render regions](https://render.com/docs/regions) | Free active projects may require verification; current limits are project/account-dependent and not guaranteed. India and Singapore are listed, and Render provides Singapore region. | Confirm the dedicated project's unbilled Free tier and active model quota in AI Studio before enabling. Select Singapore where available; no region bypass. |

Public documentation establishes a feasible no-billing configuration, not an
account-specific entitlement, availability guarantee or SLA. No account was
created, paid feature enabled or service deployed by the coding agent. If any
provider requires payment details, paid plan, unavailable region or project
verification the operator cannot complete, stop and retain the stable demo.

## Security architecture

```mermaid
flowchart LR
    A[Static demo / GitHub Pages] -->|Click: readiness GET then one scenario POST| B[Isolated demo FastAPI]
    B -->|Reserve before provider| C[(Dedicated Neon quota DB)]
    B -->|Sanitized fixed snapshot| D[Gemini generateContent]
    D -->|Strict validation| B
    B -->|Validated result + fixture hash| A
    A --> E[Local timeline and human review]
    B -.failure / quota.-> F[Deterministic mock fallback]
    F --> A
```

- `GET /v1/ready` is a lightweight process/configuration readiness check,
  restricted to the identical allowed Origin, no query parameters or secrets.
  Returns HTTP 200 `{"status":"ready"}` only when inference is enabled,
  503 `{"error":"disabled"}` when disabled/diagnostic-only, 403 for a denied
  origin. Responses are no-store. No database call, advisory lock, ledger
  read/write, provider call, or readiness guarantee for DB/provider health.
  Ordinary Pages navigation, mounting and refresh never invoke this route.
- Only `POST /v1/analyze` accepts `{"scenario":"db_timeout"}`,
  `memory_pressure` or `service_cascade`. JSON is strict, duplicates,
  extra fields, query parameters, compressed bodies and bodies over 256 bytes
  are rejected; body deadline is 3 seconds. No operator/collector/production
  endpoints, arbitrary prompts, telemetry, credentials or reviews sent.
- The server reads the same committed fixture as the default simulator,
  constructs 1-based synthetic event positions, minimizes evidence using
  existing pseudonymization/signals, and checks sufficient diagnostic support.
  Input prompt, options and schema have a 12,000-byte ceiling. One fixed
  candidate, one provider attempt, 1,800 output-token limit, 15-second
  provider deadline and 23-second outer service deadline. No tools, raw
  logs, automatic retries or executable recovery actions. Output must pass
  the existing strict grounded/citation/credential/command validation.
- The browser checks scenario and SHA-256 newline-normalized fixture identity, metadata,
  bounded response (64 KiB), evidence order/kind/service and citation membership
  before mapping fixture positions to its own exact session event IDs. React
  renders text, not provider HTML; local human review remains advisory and
  is never transmitted. Model metadata is populated only from the validated
  server response. Local abstentions and deterministic fallback are not model
  inference. An unsuccessful live attempt can still consume quota.
- One in-process operation at a time (server connection limit eight). The
  dedicated direct PostgreSQL connection takes a nonwaiting session advisory
  lock spanning inference; the transaction function atomically commits a
  reservation before any model request. At most **5 admissions in a rolling
  24 hours**, at most **1 admission per 60 seconds** across all scenarios,
  browsers, workers, replicas and restarts. Commit is never refunded on
  provider error, timeout, cancellation or crash. DB failure/lock contention
  fails closed; no in-memory quota fallback. Old records are pruned by the
  function; no names, prompts, IP addresses, tokens or telemetry are stored.
  Use the same intact quota database for every instance and deployment.
- TLS with hostname verification and channel binding for the direct Neon
  connection ([official guidance](https://neon.com/docs/connect/connect-securely)).
  Runtime role can execute the security-definer reservation function only,
  not edit/reset the ledger. No runtime migrations or schema initialization.
  Secrets exist only in Render server-side environment; failures emit fixed
  stage/category/SQLSTATE fields, never provider or database exception contents.
  App is disabled unless explicitly configured. Diagnostic-only mode forcibly
  disables inference even when the Free-tier confirmation is set.
- CORS allows one exact origin, no credentials, and checks Origin again for
  POST. The opt-in build's CSP permits only its exact inference origin
  (otherwise `connect-src 'none'`); fetch omits credentials, redirects and
  referrer. CORS is **not authentication**: non-browser callers can spoof
  Origin and exhaust the tiny shared quota. GitHub Pages origins are shared
  across that account's repository paths. No claim of bot/DDoS immunity.
  Provider-side activity may outlast a client timeout; the durable reservation
  and cooldown still apply, and the session lock bounds active local calls.
  A malicious visitor may deny inference to others by exhausting the quota.
  Cold starts, quotas, free hosting suspension, invalid results and network
  failures fall back to the existing deterministic mock; no automatic retry
  of inference. A bounded user-initiated readiness sequence can retry only
  the quota-free GET, never to maintain uptime.
- Free-tier status cannot be inferred from an API key or enforced by app
  code. The operator must retain an **unbilled dedicated project** and
  immediately disable the service if billing/tier changes. The confirmation
  flag is only an operator assertion, not automatic billing verification.
  Never reuse a production key/database or enable billing. Free hosting is
  not production-grade availability, and model selection from constrained
  leads is not proof of root cause or universal safety.

## Initial experiment checkpoint (historical)

For the current release bundle use the import instructions under Publish the opt-in Pages artifact. The initial experimental checkpoint was imported only into the feature branch:

```powershell
git status --short
git bundle verify "$HOME\Downloads\AI-Incident-Triage-live-gemini-demo.bundle"
git fetch "$HOME\Downloads\AI-Incident-Triage-live-gemini-demo.bundle" refs/heads/feature/live-gemini-demo:refs/heads/feature/live-gemini-demo
git switch feature/live-gemini-demo
git log -1 --oneline
```

Stop on a dirty tree or divergent local branch. The bundle tip identifies the
experimental commit; main and the stable tag stay on their verified baseline.

## Deployment instructions (only after explicit approval)

1. In AI Studio, make a separate project on the Free tier with no billing
   account linked. Check active `gemini-3.5-flash-lite` quota can support the
   5/24h and 1/min application ceilings (reduce the app quotas if needed).
   Create a dedicated authorization key restricted to the Generative
   Language API (see [Google key security](https://ai.google.dev/gemini-api/docs/api-key)).
   Do not grant it unrelated service-account privileges. Keep it in secure
   server-side secret storage; never paste it into chat, UI, code, build
   variables, command histories, screenshots or logs.
2. In a fresh Neon **Free** project, use a dedicated database and owner
   connection with TLS. Apply `backend/app/public_demo/quota.sql` exactly
   once. Do not re-create the schema, restore stale snapshots or reset
   quota on redeploy. From the owner SQL console or psql create a least-
   privileged login (do not use a Console-created elevated role):
   ```sql
   CREATE ROLE demo_runtime LOGIN;
   GRANT USAGE ON SCHEMA demo_quota TO demo_runtime;
   GRANT EXECUTE ON FUNCTION demo_quota.reserve() TO demo_runtime;
   ```
   Set its password through an approved secure prompt (psql
   `\password demo_runtime`); do not put an actual password in SQL history.
   Grant CONNECT to the dedicated database if needed. Check the role is not
   a schema/table owner, superuser or member of an elevated role and cannot
   select, insert, update or delete `demo_quota.admissions`. Its direct DSN
   must use `sslmode=verify-full&sslrootcert=system&channel_binding=require`
   (libpq 16+); code enforces these options. Do not use a transaction-pooler
   endpoint because the session lock must span the provider call. Do not
   enable the Neon Data API.
3. Create one isolated Render **Free** Python web service in a
   payment-method-free workspace. Use feature branch `feature/live-gemini-demo`,
   root directory `backend`, build command `pip install -r requirements.txt`,
   and start command:
   ```sh
   uvicorn app.public_demo.main:app --host 0.0.0.0 --port "$PORT" --workers 1 --limit-concurrency 8 --timeout-keep-alive 5 --log-level info --no-access-log
   ```
   Configure only server secrets `DEMO_GEMINI_API_KEY` and
   `DEMO_QUOTA_DSN`, plus `DEMO_ALLOWED_ORIGIN=https://tejahk.github.io`.
   On Render Linux set `SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt`
   (the operator's verified system CA configuration). This is a non-secret
   server environment setting, not a frontend build variable.
   Leave `DEMO_FREE_TIER_CONFIRMED=0` until the account-specific Free tier
   and active quota are verified. Set it to `1` only after confirmation.
   No privileged tokens, application database, production env file, automatic
   paid upgrade, public operations app or paid Render database. The endpoint
   uses no service health check that calls Gemini. If free hosting cannot be
   selected without payment, stop. Use Render's private server environment
   settings ([environment variables](https://render.com/docs/environment-variables)).
4. The operator has completed the bounded genuine inference and durable
   quota verification above. Do not repeat or consume quota without explicit
   authorization. Keep current server configuration, deployment and ledger.
5. The default `npm --prefix frontend run build:demo` is offline even if a
   stale `DEMO_INFERENCE_ORIGIN` variable exists. The approved live artifact
   requires both the separate `build:demo:live` command and the exact verified
   endpoint (loopback-only origins are accepted for controlled fixtures).
   Do not publish until the operator explicitly approves the release.

## Publish the opt-in Pages artifact (manual approval only)

The public visitor needs no login. Only an explicit **Request Gemini analysis**
click starts network activity: simple cross-origin `GET /v1/ready`, then at
most one `POST /v1/analyze` with the predefined scenario ID. No incident
records, review notes or credentials are sent. Stable private operator modes
remain authenticated. The browser uses at most six readiness GETs, with
5/10/15/20/20-second backoff on transient failure, a 20-second per-GET and
80-second readiness deadline, all within the existing 110-second total
budget. No custom headers or body on GET; no CORS preflight required. A cold
edge's missing CORS header/network failure or 502 can be retried only during
this explicit click. Invalid readiness, disabled or permanent rejection fails
closed without a POST. Cancellation or closing the investigation stops the
readiness attempt and any pending delay. The backend retains 15-second
provider and 23-second operation limits. No page-load/periodic keep-alive or
inference POST retry. If the edge fails again after readiness succeeds, fall
back rather than resubmitting. Cancel after a POST cannot refund quota or
promise provider execution stopped.
Live validated responses, local abstentions and deterministic fallback are
separately labeled; actual model metadata is displayed only when returned.
Citations map to exact session evidence and local review executes no actions.

### Local preview and import

Ensure Render Auto-Deploy is off so publishing source cannot redeploy backend.
Import the new checkpoint from a clean feature branch, retaining main/tag:

```powershell
git status --short
git switch feature/live-gemini-demo
git bundle verify "$HOME\Downloads\AI-Incident-Triage-live-gemini-readiness.bundle"
git fetch "$HOME\Downloads\AI-Incident-Triage-live-gemini-readiness.bundle" refs/heads/feature/live-gemini-demo
git merge --ff-only FETCH_HEAD
git log -1 --oneline
npm --prefix frontend ci
npm --prefix frontend test
```

Preview a network-free artifact and verify its CSP:

```powershell
npm --prefix frontend run build:demo
python scripts/verify_demo_artifact.py --mode offline frontend/dist-demo
```

Build the exact opt-in artifact, without making any requests:

```powershell
$env:DEMO_INFERENCE_ORIGIN = "https://ai-incident-triage-gemini.onrender.com"
npm --prefix frontend run build:demo:live
Remove-Item Env:DEMO_INFERENCE_ORIGIN
python scripts/verify_demo_artifact.py --mode live-gemini frontend/dist-demo
```

Do not use actual provider or database secrets as build variables. A local
preview of the production-origin artifact cannot make successful inference
from localhost (Render CORS is restricted to the Pages origin); for routine
interactive testing use the loopback fixture procedure below. The verifier
checks strict CSP (offline `connect-src 'none'`, live only the verified HTTPS
origin) and absence/presence of the compiled endpoint as appropriate.

### Explicit hosted update (backend first, then Pages)

1. Turn off Render Auto-Deploy. Only after approval, push the feature branch,
   not main:
   ```powershell
   git push origin feature/live-gemini-demo
   ```
   Verify Foundation checks for the exact bundle tip. Keep the existing Pages
   deployment and `phase7-stable` intact.
2. Manually deploy that exact feature commit to the existing Singapore Render
   Free service. Retain root directory `backend`, existing Python build/start
   commands, `DEMO_ALLOWED_ORIGIN=https://tejahk.github.io`,
   `SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt`, existing secret values
   and direct Neon role. Verify the dedicated project is still unbilled;
   `DEMO_FREE_TIER_CONFIRMED=1` only while confirmed and
   `DEMO_DIAGNOSTIC_ONLY=0` or unset. No migration or quota initialization;
   do not change the ledger, TLS, database grants or rate limits. The old
   Pages frontend is compatible with the added route. Deploying new Pages
   before the backend would cause safe mock fallback on readiness 404.
3. After Render reports the exact deployment successful, verify the new route
   without calling inference. One explicit readiness GET and one preflight:
   ```powershell
   $api = "https://ai-incident-triage-gemini.onrender.com"
   curl.exe -i --max-time 110 "$api/v1/ready" -H "Origin: https://tejahk.github.io"
   curl.exe -i --max-time 30 -X OPTIONS "$api/v1/analyze" -H "Origin: https://tejahk.github.io" -H "Access-Control-Request-Method: POST" -H "Access-Control-Request-Headers: content-type"
   ```
   Expect 200 `{"status":"ready"}`, no-store and exact allow-origin for
   readiness; preflight 200 with POST allowed and no allow-credentials.
   If still sleeping, wait for the deployment to become ready and repeat
   the readiness check only when needed. Do not schedule pings or health
   checks intended to keep the service awake. From Neon owner console,
   reconcile `SELECT count(*) FROM demo_quota.admissions;` before and after
   the checks. Last operator observation was four; other public visitor
   requests can legitimately change the count. These checks themselves do
   not access the ledger. Never reset or edit admissions to test.
4. Check the existing GitHub Pages Actions source and `github-pages`
   environment still permit the exact feature branch and main. Previous
   publication succeeded (operator report); retain approval/branch gates.
   Manually dispatch the same **Publish static portfolio demo** workflow:
   ```powershell
   gh workflow run portfolio-pages.yml --repo Tejahk/AI-Incident-Triage --ref feature/live-gemini-demo -f release_mode=live-gemini -f confirm_live_publication=true
   ```
   Confirm the run uses the exact checkpoint, passes tests and artifact
   verification, and publishes the expected URL. Stop if access restrictions
   block publication; do not bypass them or alter main/tag.
5. Hard reload the public page. In browser DevTools Network, verify no GET
   readiness or inference POST on load, navigation or opening analysis.
   Verify desktop/mobile layout and deterministic controls without invoking
   live inference. A cold-start click can consume quota once ready; do not
   click **Request Gemini analysis** unless a consuming request is separately
   authorized. If authorized and quota remains, wait for a normal idle
   spin-down (no keep-alives), make only one explicit request, observe
   simple readiness GET(s) then at most one inference POST, and reconcile
   the single reservation or rejection. If `memory_pressure` fails again,
   record only the sanitized server diagnostic below. Do not retry to
   diagnose the failure or assume remaining capacity from old counts.

### Sanitized provider outcome diagnostics

Render INFO-level logs now emit a warning for handled provider failures
with fixed category, predefined scenario, safe numeric upstream HTTP status
(or `none` if no HTTP response) and provider attempts. For example, this
illustrative line is **not** a measurement of the earlier failure:

```text
public_demo mode=request stage=provider_result scenario=memory_pressure category=provider_http_error provider_http_status=503 attempts=1
```

`provider_http_error` retains only the status (e.g., 401, 403, 503);
`provider_quota_exhausted` records 429. `provider_timeout` and
`provider_transport` may have no HTTP status; `incomplete_or_refused`,
`invalid_response`, `invalid_model_metadata` and `invalid_structured_output`
can describe an HTTP 200 rejected response. Unknown category/status values
are replaced by fixed labels. No raw exception, model body, prompt, DSN,
API key, IP or headers are logged. The public failure contract remains
unchanged, and the provider is never retried in this public path. If a
failure is captured, share only the sanitized line; it does not establish
why the previous memory-pressure request failed. Provider and free-host
availability are not guaranteed.

## Diagnose the deployed 503 without consuming quota

### Evidence and limits (historical diagnostic checkpoint)

The operator subsequently resolved the trust issue and verified hosted
inference as recorded above. Use this non-consuming procedure only if a
future failure requires diagnosis; the following describes the earlier 503.

The operator reports direct PostgreSQL login with `verify-full`, system
roots and required channel binding, a rotated runtime password and EXECUTE
permission. The service returns generic `unavailable` and the owner observes
zero admissions. This is consistent with a failure before a committed
reservation, but does not prove which stage failed. The previous handler
caught all exceptions without recording the stage. A Windows psql connection
cannot establish that Python's actual Render runtime, environment, CA bundle
and libpq connection parameters match.

- Runtime dependencies pin `psycopg` and `psycopg-binary` to 3.3.10. Local
  Python 3.12.16 used the binary implementation with libpq 18.7 (180007);
  tested a direct disposable PostgreSQL 17.12 connection using TLS
  `verify-full`, `sslrootcert=system` (temporary trusted test certificate),
  `channel_binding=require`, SCRAM and the identical startup options. The
  connection, timeout settings, least-privilege checks and session lock
  succeeded with zero admissions. Actual Render libpq/CA runtime not verified.
- [Neon TLS guidance](https://neon.com/docs/connect/connect-securely) requires
  libpq 16+ for `sslrootcert=system`; [Neon connection errors](https://neon.com/docs/connect/connection-errors#unsupported-startup-parameter)
  documents startup-parameter rejection by PgBouncer on pooled connections.
  This is not evidence that the reported direct DSN rejects the two timeout
  options. Do not change the connection or weaken verification speculatively.
- `quota.sql` is unchanged. `reserve()` uses a separate transaction advisory
  lock and autocommit reserves before provider execution. Local PostgreSQL
  tests verified concurrency, durable quota, roles, failure and probe safety.
  The diagnostic does not execute the write-capable function, so its execution
  and Neon-specific behavior remain unverified. Three fixed fixture snapshots
  and diagnostic leads pass locally. No provider request or quota consumption.

### Manual diagnostic deployment (operator only)

1. In Render, first turn **Auto-Deploy** off for the isolated feature service.
   Do not change the public Pages workflow or main. Import the new diagnostic
   bundle into the clean checkout (the feature branch must descend from
   `4291ae6`; stop if divergent):
   ```powershell
   git status --short
   git switch feature/live-gemini-demo
   git bundle verify "$HOME\Downloads\AI-Incident-Triage-live-gemini-diagnostics.bundle"
   git fetch "$HOME\Downloads\AI-Incident-Triage-live-gemini-diagnostics.bundle" refs/heads/feature/live-gemini-demo
   git merge --ff-only FETCH_HEAD
   git log -1 --oneline
   git push origin feature/live-gemini-demo
   ```
   Only push when ready for hosted CI; verify the exact new commit's checks.
   The coding agent does not push, deploy, merge or move the stable tag.
2. In the isolated Render service's Environment settings, set
   `DEMO_DIAGNOSTIC_ONLY=1` **and** `DEMO_FREE_TIER_CONFIRMED=0`. Keep the
   already rotated runtime DSN in server secrets (direct endpoint, not
   `-pooler`); keep the existing exact origin. No key is required for the
   diagnostic; do not display or copy any secret. Keep the existing build
   and start commands and INFO logging. Save the environment variables and
   manually deploy the diagnostic checkpoint on the feature branch, verifying
   the deployed commit. If saving triggers a deployment, ensure it uses the
   diagnostic-only settings before doing anything else. No billing changes.
3. In Render Logs, search for `public_demo mode=probe`. The startup hook
   runs once per process start, even while inference is disabled. A cold
   start may require waiting for the service; no inference POST is needed.
   The normal probe uses the *same* async libpq DSN, 5-second connection
   timeout, TLS options and startup `statement_timeout=2500` /
   `lock_timeout=1000` as admission. It has a 10-second outer bound. It logs
   Python/psycopg/libpq versions, an advisory pooled-hostname hint (not proof
   of a direct connection), server-side evidence preparation and sufficiency,
   connection/TLS session, read-only transaction, session timeouts, quota
   permissions, absence of ledger edit/read and schema CREATE privileges,
   and immediate acquisition/release of the session advisory lock. Only
   catalog checks and transient session locks are performed; close rolls
   the read-only transaction back. It neither invokes `reserve()` nor
   selects or modifies ledger records nor sends any provider request.
4. Read only sanitized `public_demo` lines. Example success (illustrative,
   not measured Render output):
   ```text
   public_demo mode=probe stage=db_connect category=ok sqlstate=none
   public_demo mode=probe stage=quota_permissions category=ok sqlstate=none
   public_demo mode=probe stage=complete category=ok sqlstate=none
   ```
   Interpret the first failing stage/category using the table below. Only
   after a named startup-option connection error, the probe makes one
   diagnostic comparison with the identical secure connection and no
   startup options, applying the timeout settings using `SET LOCAL` inside
   a read-only transaction. Its lines say `mode=probe_without_startup_options`.
   This is **not** a production retry or alternate admission path. The
   comparison can isolate startup negotiation; pooled endpoints remain
   prohibited even if the comparison succeeds. No other retry is made.

   | Stage/category | Next action |
   | --- | --- |
   | `dsn_configuration` / `invalid_connection_config`, `pooler_hostname_detected` | Check the secret's URI format and direct Neon endpoint in the Render dashboard, without printing it. Do not switch to pooling. |
   | `db_connect` / `tls_verification`, `tls_handshake`, `channel_binding` | Check Render runtime libpq version, its trusted system roots and actual direct endpoint. Never use `require`, `disable` or `channel_binding=disable` as a workaround. |
   | `db_connect` / `authentication`, `name_resolution`, `endpoint_selection`, `connection_refused` | Check secret rotation, direct host, DB name, connection access and service status privately. |
   | `db_connect` / `connection_timeout`, `deadline_exceeded`, `database_starting` | Check Neon cold start/availability and timing in the service logs. Do not increase timeouts until verified. |
   | `db_connect` / `startup_option` | Compare the two probe outcomes, verify that the DSN is direct, then review the exact compatibility defect before changing runtime connection code. |
   | `session_timeouts` / `unexpected_session_timeouts` | Verify both enforced timeout settings; do not admit with missing limits. |
   | `quota_permissions`, `ledger_privileges` / `permission_denied`, `schema_or_function_missing`, `ledger_missing`, `excessive_privileges` | Verify the dedicated database, schema/function existence and exact grants using the owner console; never grant broad rights. |
   | `advisory_lock` / `busy` | A session holds the lock; check isolated service instances. Never forcibly unlock another session or reset the ledger. |
   | `evidence_preparation`, `evidence_sufficiency` | Compare deployed commit and packaged fixture; `local_abstention` means no model call is justified. |
   | `database_error`, `unexpected_error`, other category | Share only stage/category/SQLSTATE and runtime versions. No raw exceptions, DSNs, raw logs, prompts or secrets. |

5. From the dedicated Neon **owner** SQL console, optionally reconcile without
   changing data. Compare ledger count before and after the probe. If every
   probe stage succeeds, inspect the reservation function's owner privileges
   and security-definer configuration without invoking the function:
   ```sql
   BEGIN READ ONLY;
   SELECT count(*) AS admissions FROM demo_quota.admissions;
   SELECT p.prosecdef AS security_definer,
          coalesce(p.proconfig @> ARRAY['search_path=pg_catalog, demo_quota'], false) AS fixed_search_path,
          has_schema_privilege(p.proowner, 'demo_quota', 'USAGE') AS owner_schema_usage,
          has_table_privilege(p.proowner, 'demo_quota.admissions', 'SELECT') AS owner_can_select,
          has_table_privilege(p.proowner, 'demo_quota.admissions', 'INSERT') AS owner_can_insert,
          has_table_privilege(p.proowner, 'demo_quota.admissions', 'DELETE') AS owner_can_delete
   FROM pg_proc p WHERE p.oid = to_regprocedure('demo_quota.reserve()');
   ROLLBACK;
   ```
   Expected after the reported empty ledger: count value `0` before and
   after, one function metadata row with all true.
   Do not run `SELECT demo_quota.reserve()` or use the owner DSN in Render.
6. Leave diagnostic mode enabled and send only the sanitized `public_demo`
   stage/category lines and count reconciliation for review. A successful
   probe does not reproduce the original 503 or prove genuine inference.
   In normal mode any generic exception will now log its request stage,
   such as `quota_reservation` or `provider_analysis`, but keep the same
   generic HTTP response. Do not issue a consuming request until the
   failure is understood and separately authorized. To return to a disabled
   ordinary service, remove `DEMO_DIAGNOSTIC_ONLY` while keeping
   `DEMO_FREE_TIER_CONFIRMED=0`; do not enable inference until approved.

## Local verification without real calls

Default builds and regression use the same existing tests. The separate
browser fixture (no credentials, no real model API, loopback only) can be
reproduced from repository root, with Playwright/Chromium and backend deps
installed:

```powershell
$env:DEMO_INFERENCE_ORIGIN = "http://127.0.0.1:8093"
npm --prefix frontend run build:demo:live
Remove-Item Env:DEMO_INFERENCE_ORIGIN
python scripts/verify_live_demo.py --confirm-disposable --artifact frontend/dist-demo --backend-python backend/.venv/Scripts/python.exe
```

On Linux use `backend/.venv/bin/python` (default). Pass `--chromium` if using
a separately installed browser. The browser harness returns deliberately
stubbed provider transport metadata and uses a fixture quota. It simulates
an initial 502 without CORS on readiness, checks no readiness preflight,
no request before the click, one POST per click, citations and fallback;
actual quota
atomicity, restart retention and role privileges are separately tested with
disposable PostgreSQL (`RUN_DB_INTEGRATION=1`). Neither is genuine inference.
For genuine free-tier testing the operator must provision and authorize the
dedicated unbilled project and quota DB as above, and use a private loopback
run or explicitly approved service. No credentials or account changes are
requested in chat.

## Rollback and shutdown

- Stable main and `phase7-stable` tag are untouched. To inspect stable locally,
  first ensure no uncommitted work and then `git switch --detach phase7-stable`.
  To keep experimenting use `git switch feature/live-gemini-demo`.
- To disable an experimental deployment, set `DEMO_FREE_TIER_CONFIRMED=0`,
  stop/suspend the isolated Render service, remove its Gemini secret and
  revoke the dedicated key in AI Studio. Verify requests cannot reach the
  provider. Remove/rotate its quota DSN as appropriate without clearing the
  durable ledger if the service may resume. Do not touch production keys.
- Immediate service-side stop: suspend the isolated Render service or set
  `DEMO_FREE_TIER_CONFIRMED=0` and manually redeploy. Cached live frontend
  artifacts then fall back deterministically; revoke the dedicated key if
  necessary. Preserve the ledger. Cancel any pending experimental publication
  before restoring Pages (do not cancel an already-completed deployment).
- Offline frontend rollback: verify main points to `86f77ca`, then dispatch
  its existing offline-only Pages workflow (no inference-origin variable):
  ```powershell
  git fetch origin main
  git rev-parse origin/main
  gh workflow run portfolio-pages.yml --repo Tejahk/AI-Incident-Triage --ref main
  ```
  On a future workflow version with dispatch inputs, explicitly use
  `release_mode=offline`, `confirm_live_publication=false`. Do not run the
  rollback if main has diverged from the accepted stable baseline; instead
  use the saved exact stable artifact via an approved release procedure.
  Verify Pages publishes the stable checkpoint, hard reload and inspect
  `connect-src 'none'`, deterministic simulation, citations, human review,
  and no request to Render. If the feature branch was allowed in the Pages
  environment, remove that allowance after rollback. Never force-push main,
  move the stable tag or modify production databases.
