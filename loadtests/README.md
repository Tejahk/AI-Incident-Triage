# Authorized, progressive ingestion load tests

These tests generate **simulated** telemetry only. A monitor preflight verifies the credential
represents simulated origin. Use a dedicated, disposable test database and a unique RUN_ID
per run. Never target a third-party, shared or production service without explicit authorization,
adequate capacity, a test window, monitoring and an abort plan. Do not send real tokens here.

Install k6 on a separate load generator. The default loopback smoke targets 100 ingestion requests.

| PROFILE | Arrival rate/s | Duration | Scheduled ingestion requests |
| --- | ---: | ---: | ---: |
| smoke | 10 | 10 s | 100 |
| small | 100 | 10 s | 1,000 |
| medium | 500 | 20 s | 10,000 |
| large | 1,000 | 50 s | 50,000 |
| burst500k | 10,000 | 50 s | 500,000 |

The last profile is a **target**, not a measured capacity claim. Run each stage separately;
stop if thresholds fail, latency rises, queue/dead-letter depth grows, DB/storage saturates,
or scheduled iterations drop. Plan and test capacity with progressively larger deployments.
Default server limits intentionally reject excess load; raising them requires memory, disk,
total connection budget and service-level capacity review. The global rate/capacity rows
and database are shared contention points, not unlimited horizontal scaling.

Set TELEMETRY_SIMULATED_TOKEN in the load generator environment securely (never paste
the token into chat, commit it, or pass it as a command-line argument).
Examples (shell):

```sh
RUN_ID=smoke-01 PROFILE=smoke k6 run --summary-export=smoke.json loadtests/ingestion.js
CONFIRM_AUTHORIZED=YES RUN_ID=small-01 PROFILE=small k6 run --summary-export=small.json loadtests/ingestion.js
```

For your own adequately provisioned, explicitly authorized infrastructure only, set
TARGET to its HTTPS origin and select medium, large and finally burst500k with
CONFIRM_AUTHORIZED=YES. Use a unique RUN_ID for each stage. TARGET defaults to localhost:8080.
The large profile requires a capable load generator; max VUs are bounded. A run uses
constant arrival rate, so dropped iterations are reported separately from sent requests.
Thresholds: zero dropped iterations, >99% durable acknowledgments, zero unexpected
responses and request p95 below 500 ms (tunable with P95_MS). 429/503 count as overload,
not successful admissions. Profiles do not retry, so counts represent original requests.

After each run, monitor `/api/telemetry/monitor` with the simulated token until pending jobs drain.
Reconcile by run source using `loadtests/sql/reconcile.sql` on the dedicated database.
Compare unique reservations, materialized events, pending/dead and inconsistent counts
with the k6 summary. Network timeouts can have ambiguous outcomes: a committed reservation
may exist even when a response was not received. Do not count HTTP acknowledgments alone as
materialized events. Record environment, replica counts, connection budgets, profile,
summary, reconciliation, CPU/memory/disk and worker backlog. Never delete unresolved jobs.
The local smoke script is a separate bounded Python test, not a substitute for k6.
Generated JSON summaries should be retained separately from source; avoid storing credentials.

## Diagnose overload before raising limits

For each k6 run, compare `ingest_reject_*` counters with total `ingest_overload`.
Application responses carry the bounded `X-Ingest-Rejection` header for rate, local
in-flight, pool wait/timeout, queue capacity and DB failures. Responses without a
recognized reason are counted as `upstream_or_unclassified` (for example, an overloaded
proxy or Uvicorn); do not guess a reason from status code alone. The monitor endpoint
adds per-API-process, per-authenticated-origin rejection counters since startup and
local pool stats. A load-balanced monitor sample is not a cluster-wide total; use
k6 response counters for the cross-replica breakdown. Pool counters include monitor
requests and other origins; they reset on process restart. `requests_queued` denotes
acquisitions that waited, not necessarily timeouts. `requests_wait_ms` is cumulative.

Use the disposable test DB for a database-only profile (not an HTTP benchmark).
From backend with the configured virtual environment, environment variables set to
the dedicated loopback PostgreSQL and no running producers/workers:

```sh
CONFIRM_AUTHORIZED=YES INGEST_RATE_PER_SECOND=500 PYTHONPATH=. python ../loadtests/db_profile.py
```

In PowerShell set those variables via `$env:CONFIRM_AUTHORIZED="YES"`,
`$env:INGEST_RATE_PER_SECOND="500"`, and `$env:PYTHONPATH="."` before running the Python
script. It submits 400 simulated single-event jobs with 16 producer threads, then drains
with two worker threads. Sampled lock observations come from pg_stat_activity every
approximately 10 ms; repeated sightings of a waiter are not distinct lock incidents.
Use the same resource budget/configuration for comparisons. Never extrapolate
the separately measured worker drain rate to sustained end-to-end HTTP capacity.

### Bounded HTTP concurrency/pool comparison

`concurrency_profile.py` sends exactly 1,000 unique simulated events to two
loopback API processes at a nominal 500 requests/s with at most 64 client threads.
It samples PostgreSQL locks, captures reason headers, per-replica pool deltas,
HTTP p95 (all responses and accepted responses), and reconciles a fresh SQL snapshot
after the queue drains. It is a short diagnostic, not k6 or a capacity certification.
A function call may appear in pg_stat_activity as the outer SQL statement rather
than the inner relation; compare total lock samples, not inferred inner-row counts.

On an isolated local developer/test database only, run migrations, start two
workers and two API instances on loopback ports 18000 and 18001 with the same
credentials and the desired `INGEST_CONCURRENCY` and `DB_POOL_SIZE` per API.
Keep the rate limit at 500/s for a comparable diagnostic. PowerShell or shell
environment variables must be set privately; do not expose database credentials.
From the repository root, using the backend virtual environment:

```sh
CONFIRM_AUTHORIZED=YES PYTHONPATH=backend python loadtests/concurrency_profile.py
```

Try 16/8, then 24/8, then 24/12 only if connection/memory budgets permit; restart
the two APIs between runs to apply config. Keep authenticated ingestion limits,
the worker count and the database identical. Do not use the script on a running
production workload. Measured execution-environment results are preserved under
`results/concurrency-2026-12-19/`. Repeat ordinary k6 smoke and medium on the laptop
after migration 003; do not raise the defaults based on a two-second test.

## Manual GitHub Actions benchmark (standard hosted runner)

After publishing the checkpoint to main, verify the repository has free included
Actions minutes and artifact storage available. Do not dispatch if this would
incur charges. Use **Actions → Bounded ingestion performance → Run workflow**,
select main, then run once. No repository secrets, hosted public endpoints,
paid runners, or external telemetry services are required. The workflow does
not run on push or pull requests. It has a 20-minute job limit and a concurrency
group to serialize runs.

The job builds a fresh Docker Compose project on the GitHub-hosted runner using
temporary randomly generated credentials, a disposable PostgreSQL volume, two
API and two ingestion worker replicas, the detector and disabled AI. A CI-only
override removes the web host port and makes the Compose network internal.
The pinned-version k6 container shares only the web container's network
namespace and targets its loopback URL. The runner checks network isolation
before starting load. The CI-only shared ingestion rate limit is 600/s (headroom
for 500/s); per-API inflight limit 16, pool size 8 and existing queue bounds are
unchanged. These are fixed diagnostic settings, not new deployment defaults.

The workflow runs smoke (100), small (1,000), then medium (10,000) sequentially.
It never runs large or burst500k. Each stage must exit successfully, submit
exactly the scheduled number of ingestion HTTP requests with zero drops,
acknowledge over 99%, have zero unexpected responses and ingestion p95 below 500 ms. After each stage,
wait up to 90 seconds for jobs to drain, then reconcile a single SQL snapshot.
The console audit records only the acknowledged simulated event IDs; the
acknowledged, reserved and materialized ID sets must match exactly, with no
duplicates, outstanding capacity, pending/dead/inconsistent jobs, real events
or AI jobs. Missing measurement data fails closed. Any failed or incomplete
gate skips all later profiles. Throughput reports actual k6 submission and
acknowledged event rates; raw scheduler iteration rate is reported separately.
These include run overhead and do not establish sustained capacity.
The ID audit adds some instrumentation overhead.

The k6 v1.0.0 constant-arrival executor can select a final arrival timer at the
duration boundary (observed on run 50638492049). In CI only, iterations at or
beyond the nominal count return before submitting any request. The separate
`ingest_scheduler_boundary_skips` counter records those no-ops; at most one is
permitted. The gate requires `ingest_sent` and tagged
`http_reqs{operation:ingest}` to equal the configured count, with raw completed
iterations equal to sent plus skips. No drop, response or SQL threshold is
relaxed. Throughput and acceptance use actual submissions, not no-op iterations.
Two or more boundary skips, missing counters or any extra actual submission
fail the gate. The old artifact remains a failed run.

Open the workflow's **Artifacts** and download `simulated-ingestion-<run>-<attempt>`.
The archive is retained for seven days. It includes run configuration/stage
status, per-profile canonical k6 summary, simulated acknowledgment/monitor log,
SQL reconciliation and gate report, including completed evidence on failed
stages. It contains no API keys or database credentials. JSON fields that cannot
be verified remain null or explicitly unavailable; an omitted k6 drop metric
is interpreted as zero only when the exact request and scheduler accounting
confirms it. The disposable project and volume are removed after reports are
written, even on failure. A forcibly cancelled hosted job may not finish uploading.

These are runner-specific measurements with INFO logs, not a laptop retest,
incident-candidate stress test, long-duration test or a 500,000-request capacity
certification. Review failure reasons before rerunning; do not raise production
limits or dispatch repeatedly to evade quotas.

Offline gate/sequence tests (no network or Docker):

```sh
python -m unittest discover -s loadtests/tests -p 'test_*.py' -v
node --experimental-vm-modules --test loadtests/tests/test_ci_ingestion.mjs
```

The SQL fixture test is opt-in and intentionally creates a dead job in a newly
created, disposable PostgreSQL database. With the backend environment and
dedicated DB settings configured, run from repo root:

```sh
PYTHONPATH=backend RUN_CI_DB_TEST=1 backend/.venv/bin/python -m unittest discover -s loadtests/tests -p 'test_*.py' -v
```
