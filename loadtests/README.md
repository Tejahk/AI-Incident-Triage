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
Reconcile by run source using `loadtests/reconcile.sql` on the dedicated database.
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
