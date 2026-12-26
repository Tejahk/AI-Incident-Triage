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

## Phase 2 extension: Laptop benchmarks and contention tuning (2026-12-19)

Resumed from `a54ac880fd1f3aa96c0f36cd63812a5fd0848ae6`. No Phase 3 work.

### Actual laptop k6 results (user-reported, pre-tuning)
| Profile | Requests | Accepted and persisted | Overload rejected | HTTP p95 |
| --- | ---: | ---: | ---: | ---: |
| Smoke | 101 | 101 | 0 | Not reported |
| Small | 1000 | 1000 | 0 | Not reported |
| Medium, 500 requests/s target | 10001 | 4107 | 5894 | 239.64 ms |

Medium SQL reconciliation: 4107 reserved, 4107 materialized, 0 pending, 0 dead,
0 inconsistent. Zero observed accepted-event loss; 41.07% acceptance. The 5894
overload rejections are not accepted events. The medium profile did not pass the
>99% acceptance threshold. Historical response reason breakdown was not captured;
there is insufficient evidence to assign these rejections to rate, pool, queue or server
limits individually. No benchmark capacity extrapolation.

### Controlled investigation (local PostgreSQL 17.12, not laptop or HTTP/k6)
400 simulated one-event jobs, 16 producer threads, then two worker threads drain;
pool max 8, rate limit 500/s; sampled pg_stat_activity locks about every 10 ms.
All 400 materialized in each run. Raw measured JSON is in loadtests/results.

| Metric | Original a54ac88 | Optimized comparison | Guarded repeat |
| --- | ---: | ---: | ---: |
| Admission jobs/s | 303.7 | 295.6 | 272.8 |
| Worker-only drain jobs/s | 630.0 | 2376.0 | 2013.9 |
| Capacity-row lock observations during admission | 326 | 61 | 69 |
| Rate-row lock observations during admission | 14 | 54 | 48 |
| Pool acquisitions queued / total | 800/1202 | 800/852 | 799/853 |
| Cumulative pool wait (ms) | 10845 | 11064 | 11706 |

Lock observations are repeated samples, not unique lock incidents or precise durations.
The capacity-row hotspot was verified, but admission throughput did not improve; pool
waiting remains substantial and the shared rate row remains contended. Worker-only
drain improved, not a demonstrated end-to-end throughput improvement. No limits raised.

### Changes and regression verification
- Admission writes job and validates deferred identity constraints before locking capacity;
  skips redundant lookup for all-new identity reservations. Queue-full rollback remains atomic.
- Workers claim up to eight jobs, bulk-persist by origin, release capacity once per successful
  group of jobs. Failed groups roll back before isolating individual jobs; dead letters remain
  durable and replayable. Outer transaction rollback leaves accepted jobs intact.
- Fixed-cardinality rejection headers and per-process origin counters; monitor adds bounded
  pool stats and in-flight count. k6 records per-reason counters, including unclassified
  upstream rejections; no secrets or raw database errors exposed. Counters reset at restart.
- 25/25 backend against real PostgreSQL, 2/2 collector, 4/4 frontend (31/31 total).
  Real bounded pool saturation, batch rollback, mixed-origin poison isolation, capacity and replay
  covered; actual PostgreSQL-backed API test accepted two jobs and classified third as queue
  capacity rejection, then materialized both. Production build and k6 script syntax passed.

### Remaining blockers / handoff
- Docker/k6 runtime unavailable here; repeat the laptop medium profile with updated
  reason counters, monitor and SQL reconciliation; use smaller profiles first and stop
  on failure. Inspect per-replica pool wait, in-flight counts, queue depth and DB locks.
- Tune the rate/admission design based on observed rejection breakdown, not on assumed
  laptop overload causes. No capacity or concurrency limits increased; no 500,000-request
  run or capacity claim. GitHub Actions for this checkpoint pending push.
- Phase 3 remains unstarted.

## Phase 2 extension: Admission-path optimization (2026-12-19)

Resumed at `d1753a6b830000c13327546437bbe9e4434337b2`; GitHub Actions run #4
(50481215095) independently verified successful.

### Laptop retest (user-reported, before this checkpoint)
- Medium 500 requests/s: 5203/10000 accepted and persisted (52.03%); 4797
  `inflight_limit` rejections, HTTP p95 208.83 ms, zero lost accepted events,
  zero dead jobs. Previous medium: 4107/10001 accepted, p95 239.64 ms.
- In-flight rejection is now evidenced, but increasing in-flight limits alone
  cannot eliminate time spent waiting on DB connections and shared rate/capacity rows.

### Controlled local HTTP comparison
Two loopback APIs and two workers, PostgreSQL 17.12, 1000 simulated requests
nominally 500/s, 64 client threads max, unique source per run. Configurations are
in-flight/pool **per API process**, with worker settings unchanged; no default
limits increased. Raw measurements in `loadtests/results/concurrency-2026-12-19/`.

| Config | Baseline accepted | Baseline HTTP p95 ms | Final accepted (individual runs) | Final HTTP p95 ms |
| --- | ---: | ---: | --- | --- |
| 16/8 (default) | 511 | 263.22 | 835, 909 | 193.63, 172.93 |
| 24/8 | 459 | 322.24 | 902, 958 | 190.74, 171.16 |
| 24/12 | 486 | 345.01 | 904 | 227.35 |

All completed comparisons reconciled accepted/reserved/materialized counts,
zero outstanding capacity. Corrected repeats explicitly verified 0 dead and
0 inconsistent; all overloads were `inflight_limit`. One initial 24/12 run
aborted at a stale reconciliation snapshot (query preceded queue drain); later SQL
showed 911 reservations, 911 materialized, 0 pending/dead/inconsistent. No HTTP
acceptance figure claimed for that aborted run; fixed harness to query after drain.

Default 16/8 baseline versus final repeat: cumulative API pool wait 23230 -> 881 ms,
queued acquisitions 980 -> 178, total sampled lock observations 1009 -> 10.
These are approximate repeated lock observations, not unique incidents or exact
wait duration. Function execution is attributed to its outer SQL query, so inner
capacity-row observations are not directly comparable. A preliminary rate-autocommit
+ pipeline-only trial largely eliminated sampled rate-row waits but shifted contention
to capacity; the final database-function change superseded that pipeline.

### Implementation and guarantees
- Atomic rate UPSERT in autocommit releases the rate row immediately, preserves
  global per-origin fixed windows, still precedes body reading, and restores pool mode.
- Migration 003: one invoker-rights PostgreSQL function atomically reserves identities,
  checks concurrent conflicts, inserts durable jobs, checks deferred FK and guards
  queue capacity. Implicit commit precedes 202; conflict or over-capacity rolls back
  all reservations/jobs. Byte accounting matches previous JSON encoding, including
  partial replay. No limits raised; no change to the synchronous contract or auth.
- 28/28 backend against real PostgreSQL, 2/2 collector passed. Added partial replay,
  exact byte accounting, concurrent conflicting admission, budget rollback and pool
  mode regression coverage. Unchanged frontend was not rerun.
- Added guarded loopback HTTP concurrency diagnostic and measured result records.

### Remaining limits and handoff
- No tested config met the >99% acceptance target; 958/1000 is the best short local
  result, not sustained or laptop capacity. Keep default 16/8 until laptop testing.
- Apply migration 003 in Docker and verify Actions; run smoke/small then medium on
  laptop with the new checkpoint, compare reason counters, pool waits and reconcile.
  Consider bounded 24/8 only after confirming total DB connection/headroom budget;
  24/12 did not demonstrate further improvement. No 500k benchmark attempted.
- No change to Phase 3 status.

## Phase 2 extension: final laptop retest (reported)

Checkpoint `71a28ac053c9406d270182bf3475e798cebcd76e`. User-reported medium
profile: 9,708 accepted out of 9,985 HTTP requests (97.23%), 482.22 requests/s,
HTTP p95 180.28 ms, 277 `inflight_limit` rejections and 16 dropped iterations.
Acceptance threshold >99% and zero-drop threshold both unmet; p95 is below the
default 500 ms threshold. Unexpected-response threshold not independently
verified. The reported HTTP and dropped counts total 10,001 iterations; no
attempt to silently adjust the counts. SQL reconciliation (accepted/reserved/
materialized, outstanding and dead jobs) was not provided for this retest:
accepted-event persistence and zero-loss/dead-job claims remain unverified.
No post-Phase-3 load benchmark has been run.

## Phase 3: rule-based incident operations

**Status:** Implemented, locally verified, pending Docker/CI and visual acceptance.
- Migration 004 adds origin-scoped incidents, evidence/audit timelines, indexed
  telemetry search and durable transactional detection outbox (including existing
  candidate events). Independent bounded detector uses deterministic rules,
  trace correlation across services, five-minute non-trace grouping, durable
  retries and retained dead detection jobs.
- Separate origin-scoped operator credentials, bounded operations pool and
  request limits; authenticated keyset-paginated telemetry, incident and timeline
  APIs, severity/status/assignment/resolution/reopen workflow and atomic audit.
- React operations dashboard uses actual API/database records; distinct real and
  simulated sessions, evidence details, filters, and workflow controls. Existing
  system health and ingestion contracts retained.
- Verification: 31/31 backend tests with real isolated PostgreSQL 17.12 (including
  migrations, sync/async detection, correlation, idempotency, scope isolation,
  pagination, transitions and retained failure); 2/2 collector tests; 6/6 frontend
  tests; TypeScript and production build passed. Total 39/39.
- Docker is unavailable in this environment; browser visual acceptance and GitHub
  Actions remain pending. Phase 3 index/outbox overhead, detector throughput and
  backlog limits have not been benchmarked. Operator credentials are scoped shared
  tokens, not individual audited user identities. Public deployment is not approved.
- Next: apply migration 004 on laptop, verify detector and operator credentials,
  desktop/mobile dashboard, CI and SQL reconciliation; rerun bounded authorized
  load profiles with detector enabled. Phase 4 not started.

### Phase 3 manual acceptance (user-reported)
- User accepted Phase 3 from `496e412`; simulated payment-service application
  error incident manually assigned to Sai Teja, moved to in progress, resolved
  with notes, and evidence/transition timeline verified. This records reported
  manual acceptance, not new independent CI or benchmark evidence.
- Phase 3 performance verification remains pending: laptop medium profile
  threshold failures and SQL reconciliation are unchanged; no detector-enabled
  benchmark or 500,000-request capacity claim.

## Phase 4: evidence-grounded AI analysis

**Status:** Accepted for verified scope (2026-12-20): foundation and manual
workflow acceptance, simulated genuine Gemini inference and bounded hosted
ingestion. See final acceptance record below for limitations.
- Migration 005 retains origin-scoped evidence snapshots, bounded analysis jobs,
  validated results, requested/reported model, latency, available provider token
  usage, attempt and failure metadata, and explicit review notes/decision.
- Configurable disabled/mock/OpenAI modes; independent worker, per-attempt
  deadline and maximum two transient retries, durable job failure/lease handling,
  no recovery execution. Real-origin external inference requires explicit opt-in.
- At most 20 linked records; raw logs, identifiers and arbitrary attributes
  omitted, service aliases and allowlisted features only. Insufficient evidence
  abstains locally; strict JSON schema and citation membership validation reject
  unsupported IDs/malformed output. Sensitive output checks and no provider tools.
  Semantic grounding and redaction are not infallible; no correctness claim for
  model-generated hypotheses. Provider usage unknown on failed calls is not
  fabricated.
- UI: analysis history, ranked hypotheses and citations, uncertainty, advisory
  recovery suggestions, abstention/failure states, explicit mock/model labeling,
  metadata and human accept/reject review. Existing origin scopes preserved.
- Verification: 38/38 backend tests with isolated PostgreSQL 17.12, 2/2 collector,
  8/8 frontend (48/48); TypeScript production build and dependency check passed.
  Provider integration tested with stubbed transport, not external inference.
- Remaining: apply migration 005 and verify Compose/CI, desktop/mobile analysis
  UI, authorized genuine inference and token metadata with a configured provider
  key. Phase 2/3 performance/reconciliation remains outstanding. Individual
  operator accounts, TLS and public deployment hardening remain pending.
- Next: accept Phase 4 only after manual verification; Phase 5 not started.

### Phase 4 verification (2026-12-19)

Verified clean main at `f8de98d1703366915d489b7c831b94a5f1b1dfb2` before work,
restored from the verified Git bundle. Phase 5 remains unstarted.

- GitHub Actions Foundation checks #7 (run 50493610780), triggered by push
  for `f8de98d`: completed successfully. This verification commit has not
  been pushed or run by Actions.
- PostgreSQL 17.12: migrations 001-005 applied; populated 004-to-005 upgrade
  independently verified on a disposable database. One existing simulated
  event, incident and evidence timeline row survived; five migrations and zero
  analyses after upgrade. Reapplying migration 005 was idempotent.
- End-to-end local services: two loopback API replicas, two ingestion workers,
  detector, analysis worker (mock mode), production React build via Vite preview.
  Actual HTTP API/database readiness and correlated simulated evidence verified.
  Compose YAML parses, but Docker runtime/CLI and daemon are unavailable, so
  container startup and migration service exit status cannot be verified here.
- Desktop 1440x900 and mobile 400x689: Chromium headless screenshots visually
  inspected; actual UI sign-in, two-event correlation, mock analysis, evidence
  citations, metadata, desktop accept and mobile reject persisted. No page
  errors, document horizontal overflow or automatic recovery actions; SQL
  confirmed both reviews, mock inference labels, null token counts and unchanged
  open incident. Mobile table scroll remains intentionally contained.
- Confirmed defects fixed: mobile grid's auto minimum expanded a 400px document
  to 674px and obstructed touch interaction; changed the mobile column to
  `minmax(0,1fr)` and verified the 400px layout and touch flow after rebuild.
  Analysis regression's disabled/real-opt-in assumptions now explicitly set
  test settings instead of inheriting the local AI_PROVIDER environment.
  No runtime analysis/authentication/ingestion behavior changed.
- Regression: 38/38 backend against PostgreSQL with AI_PROVIDER=mock, 2/2
  collector, 8/8 frontend (48/48); production TypeScript build and pip check pass.

#### Measured local performance and reconciliation

Existing `loadtests/concurrency_profile.py` on isolated loopback infrastructure,
PostgreSQL 17.12, two APIs (16 inflight/8 pool each), two ingestion workers,
detector and mock analysis worker running, nominal 500 requests/s, 64 client
threads maximum. Nine logical CPUs visible; exact host capacity not established.
This is an INFO-log ingestion-only diagnostic, not detector-candidate throughput,
concurrent model inference, k6, or laptop/production performance.

- 1,000/1,000 HTTP 202 accepted; 499.47 requests/s over 2.0021 seconds;
  all-response and accepted p95 2.48 ms. No overload or unexpected responses.
- Fresh SQL reconciliation: 1,000 reservations, 1,000 materialized, 0 pending,
  0 dead, 0 inconsistent, 0 outstanding jobs/events/bytes. No accepted loss
  for this isolated run. Raw output:
  `loadtests/results/phase4-verification-2026-12-19/loopback.json`.
- The benchmark does not establish the 500,000-request target or close the
  laptop medium profile's unmet acceptance/drop thresholds. Laptop SQL records,
  raw k6 summary and detector-enabled candidate/load measurements are not
  available here. k6 CLI is unavailable; no dropped-iteration metric is claimed.

#### Remaining blockers and next step
- Genuine OpenAI inference not attempted: no provider credential configured,
  and provider-network access is not available in this environment. Mock
  and stubbed transport tests are not genuine model inference. Operator
  must explicitly configure a privately held valid API key, a compatible
  model and AI_PROVIDER=openai on authorized infrastructure; keep
  AI_ALLOW_REAL=false for simulated verification. Request analysis on a
  two-record correlated simulated incident and verify completed model label,
  citations, actual provider metadata, usage and review.
- On laptop, preserve the database volume and existing credentials, run
  `docker compose up --build -d --scale api=2 --scale worker=2`,
  `docker compose ps -a` and `docker compose logs --no-color migrate`;
  verify migration 005 exit 0 and healthy services including analysis worker.
  Re-run authorized k6 smoke/small/medium profiles and reconcile each source
  using `loadtests/reconcile.sql`; also reconcile the previous laptop final
  run against its original source. Never increase scale past available capacity.
- Push reviewed verification checkpoint and confirm GitHub Actions for the
  new commit. Phase 4 local mock visual verification passed; full acceptance
  still pending Docker, genuine inference and laptop reconciliation/performance.
  Phase 5 requires explicit approval.

### Phase 4 Windows acceptance and refresh feedback (2026-12-20)

- Resumed clean main at `f5ed2631b0b6a0fa810dbe79a476be485807c8c9`.
  GitHub Actions Foundation checks #8 (run 50500930275) for that commit
  independently verified successful.
- Windows laptop acceptance (user-reported): Docker Compose startup and API
  and PostgreSQL health checks passed; simulated telemetry ingestion,
  correlated incident evidence, mock analysis and explicit human review
  accepted. These are manual reports, not a new cloud runtime test or genuine
  model inference. Existing PostgreSQL migration, desktop/mobile and
  benchmark verification records are retained above.
- Analysis panel now indicates initial loading and refresh in progress,
  prevents duplicate manual refresh requests during a fetch, and displays
  the local date/time of the last successful history fetch. Prior records
  remain visible during refresh. Failed refresh retains the previous
  timestamp and displays an error and a retry option; automatic polling
  pauses on failure and resumes after a successful explicit refresh if work
  remains active. The timestamp represents fetching history, not the model's
  inference time. No backend, auth, ingestion or incident workflow changes.
- Targeted frontend regression tests cover initial loading, manual refresh,
  duplicate suppression, stale-result/timestamp retention on error, recovery
  and automatic polling completion. All 10/10 frontend tests passed;
  TypeScript production build passed. Backend and collector were unchanged
  and not rerun; prior verified counts remain 38/38 and 2/2 respectively.
- Genuine inference remains pending: user reports zero provider API credits.
  Mock and stubbed responses must not be claimed as genuine inference.
- Laptop performance and historical SQL reconciliation remain pending
  because of laptop stability limitations. No new stress test or capacity
  claim. Preserve the existing measured local loopback results and prior
  threshold failures; do not increase load on an unstable laptop.
- Next: publish this refresh-feedback checkpoint and verify GitHub Actions;
  complete genuine inference when authorized credits are available and
  reconciliation on stable, adequately provisioned infrastructure.
  Phase 5 not started and remains locked pending explicit approval.

### Phase 4 Gemini provider and refresh acceptance (2026-12-20)

- Resumed clean main at `c30a216408d92ee922c944695278302c0a8d8104`.
  User-reported Windows manual analysis refresh verification passed.
  GitHub Actions Foundation checks #9 (run 50633796663) independently
  verified successful for c30a216.
- Official Google [pricing](https://ai.google.dev/gemini-api/docs/pricing),
  [structured output](https://ai.google.dev/gemini-api/docs/structured-output),
  [REST API](https://ai.google.dev/api/generate-content) and
  [3.5 Flash-Lite model](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite)
  documentation checked. 3.5 Flash-Lite lists free input/output and structural
  JSON schema support; 2.5 Flash-Lite also lists free pricing but access is
  restricted to prior active users. Free-tier limits and eligibility vary;
  Google may use free-tier content to improve products.
- Optional Gemini adapter added; disabled, mock and OpenAI modes retained.
  Defaults to 3.5 Flash-Lite with 2.5 Flash-Lite as the legacy option.
  Dedicated key is injected only into the analysis worker in Compose.
  Gemini is simulated-origin only, independently of AI_ALLOW_REAL, enforced
  by admission/history, worker dispatch and migration 006's check constraint.
  Existing evidence minimization, shared strict schema, citations, abstention,
  human review, fixed HTTPS destination, bounded response, timeout and retry
  controls retained. Quota rejection is not retried or routed elsewhere.
- PostgreSQL 17.12 isolated test database: all six migrations applied and
  migration idempotency checked; 45/45 backend tests (including seven Gemini
  tests and extended durable workflow test), 2/2 collector tests, 10/10
  frontend tests (57/57 total). TypeScript production build passed.
  External inference responses in tests are stubbed, not genuine.
- No paid services or live Gemini calls used. Genuine inference pending:
  configure a privately held authorized Gemini key in a billing-disabled
  free-tier project and confirm model availability before testing only
  sanitized, wholly synthetic incidents; see README. Provider billing tier
  cannot be verified by the adapter. OpenAI inference remains pending due to
  zero API credits. Windows Docker migration 006/startup and this checkpoint's
  GitHub Actions are pending publication and laptop verification.
- Previous performance results, unmet thresholds and pending laptop SQL
  reconciliation remain unchanged. Laptop stability limits additional load;
  do not increase scale without adequate authorized infrastructure.
- Next: publish checkpoint, verify Actions, apply migration 006 on Windows,
  and perform authorized free-tier simulated inference and review. Phase 5
  remains locked pending explicit approval.

### Phase 4 genuine Gemini acceptance and hosted benchmark workflow (2026-12-20)

- Resumed clean main at `bf048cd77fbe1f6a120bc12f9a4c11c250a2151f`.
  GitHub Actions Foundation checks #10 (run 50635644022) independently
  verified successful for that commit.
- User-reported successful genuine Gemini inference with simulated evidence:
  3,656 ms latency, 182 input tokens, 233 output tokens, one provider attempt,
  two evidence citations, and accepted human review. This records the Windows
  manual acceptance, not an independently repeated model call. No real telemetry
  was authorized for Gemini. OpenAI genuine verification remains pending.
- Added manual-only bounded ingestion performance workflow using a single
  standard GitHub-hosted runner, one isolated internal Docker network with
  no published ports, disposable DB and temporary masked credentials,
  simulated telemetry and disabled AI. Fixed CI configuration: two API and
  two ingestion workers, detector active, 16 inflight/8 pool per API,
  shared rate limit 600/s and unchanged queue bounds. No production defaults
  changed. Smoke (100), small (1,000), medium (10,000) run sequentially,
  stopping at the first failed gate. No large or 500k profile is enabled.
- Each stage requires successful k6 exit, full scheduled iterations, zero
  drops/unexpected responses, >99% acknowledgments, p95 <500 ms, recorded
  throughput and exact acknowledgment/reservation/materialization ID equality.
  Bounded SQL drain reconciliation verifies pending/dead/inconsistent jobs,
  capacity counters, detection backlog and real/AI records; incomplete
  measurements fail closed. Retain measured summaries, acknowledgment logs,
  SQL snapshots, stage/gate status and configuration as seven-day artifacts.
  Teardown removes only the isolated test project and volume.
- Verification: 10/10 targeted benchmark tests passed, including the
  pending/materialized/dead-job SQL fixture against disposable PostgreSQL
  17.12 and progression/cleanup tests with mocked Docker commands. JavaScript
  syntax and workflow/Compose YAML syntax checked. Routine CI runs offline
  gate tests; the SQL fixture is opt-in for a fresh dedicated database.
  Docker and k6 binaries unavailable in this execution environment; full
  workflow execution and actual k6 reports remain pending. No paid services
  were used or benchmark measurements fabricated.
- Next: publish this checkpoint, verify Foundation checks, then manually
  dispatch Bounded ingestion performance on main only after confirming free
  Actions minutes/artifact storage. Download and inspect actual artifacts;
  stop at failed gates. Preserve prior laptop benchmark/SQL reconciliation
  limitations; hosted INFO-log measurements are separate and cannot certify
  laptop, detector throughput, sustained or 500,000-request capacity.
  Phase 5 remains locked pending explicit approval.

### Phase 4 hosted benchmark acceptance and scheduling correction (2026-12-20)

- Resumed clean main at `698a67cd41688876c3ed4ca8922aa00531e6352f`.
  Foundation checks #11 (run 50638348379) independently verified successful.
  Independently inspected GitHub Actions performance run 50638492049,
  job 156253039314 and artifact 17371416115. Original ZIP digest matched
  GitHub. Run failed only at small's exact iteration count; artifact upload
  and cleanup succeeded, medium correctly did not run.
- Original measured hosted results (four logical CPUs, simulated INFO logs,
  AI disabled): smoke 100/100 accepted and persisted, 9.9762 requests/s,
  p95 4.8816 ms, passed; small 1001/1001 accepted and persisted against
  nominal 1000, 99.9659 requests/s, p95 4.1515 ms, failed count gate.
  Both zero dropped iterations, overload, unexpected responses, lost accepted
  events, dead/pending jobs and outstanding capacity. Independently matched
  each console acknowledgment ID to reservation/materialization sets and
  the deterministic per-iteration IDs, including small index 1000.
  Original measurements and failed gate preserved in
  `loadtests/results/ci-50638492049/`.
- Investigation: k6 v1.0.0
  [constant-arrival executor](https://github.com/grafana/k6/blob/v1.0.0/lib/executor/constant_arrival_rate.go#L327-L365)
  selects between its arrival timer and regular-duration context. The final
  timer can be selected at the boundary before the duration cancellation.
  The extra iteration was a genuine HTTP request, not a lost event or
  arithmetic error. CI now stops HTTP submission at the zero-based request
  budget, records boundary no-ops, requires exact custom sent and tagged
  HTTP-request counts, and checks raw iterations = sent + at most one no-op.
  Drops must remain zero; unchanged acceptance, p95, duplicate, overload
  accounting, exact ID, SQL, safety and progressive gates apply. No change
  to ordinary non-CI load profiles or production code.
- Verified locally with official k6 v1.0.0, isolated fresh PostgreSQL 17.12,
  one FastAPI and one ingestion worker plus detector, disabled AI, loopback
  only. Smoke: 101 raw iterations, 100/100 actual sent/accepted/persisted,
  9.9828 requests/s, p95 4.3954 ms. Small: 1001 raw iterations, 1000/1000,
  99.9139 requests/s, p95 3.6647 ms. Both one accounted boundary no-op,
  zero dropped iterations, overload, unexpected responses, loss/dead/pending
  jobs and outstanding capacity; both passed all gates. Original local
  measured reports preserved under `loadtests/results/ci-boundary-local-2026-12-20/`.
  No medium test attempted here.
- Regression: 14/14 Python tests passed with the disposable PostgreSQL SQL
  fixture; 5/5 JavaScript tests against k6 module doubles passed, including
  cap, multiple boundary no-ops, actual overrun, incomplete accounting and
  existing isolation checks. Routine Foundation CI includes both suites
  (SQL fixture remains opt-in).
- Next: publish correction, verify Actions, manually dispatch the current
  main workflow within free allowance; progress to medium only if smoke and
  small pass. Docker unavailable locally, so hosted workflow performance
  after correction remains pending. Historic laptop reconciliation and
  larger-capacity claims remain unresolved. Phase 5 not started.

### Phase 4 acceptance for verified scope (2026-12-20)

- Resumed clean main at `6efb6ac3b29296ad1621dc3498c07683ccc8bfd1`.
  Independently verified Foundation checks #12 (run 50650948198) and
  Bounded ingestion performance #2 (run 50651006908, job 156292330670)
  both successful on this commit. Artifact 17375493571 downloaded;
  SHA-256 verified against GitHub. All three gates independently replayed
  from original k6 summary, console and SQL snapshot with identical results.
  Preserved measured reports at `loadtests/results/ci-50651006908/`.

| Profile | Sent | Acknowledged/persisted | Acceptance | Overload | Requests/s | Accepted/s | p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Smoke | 100 | 100 | 100% | 0 | 9.98 | 9.98 | 4.39 |
| Small | 1,000 | 1,000 | 100% | 0 | 99.90 | 99.90 | 4.27 |
| Medium | 10,000 | 9,970 | 99.7% | 30 | 499.40 | 497.90 | 8.67 |

- Each stage had one scheduler boundary no-op and exact scheduled HTTP
  submissions. All 30 medium rejections were inflight_limit; no unexpected
  responses or duplicates. Zero dropped iterations, accepted-event loss,
  pending/dead/inconsistent jobs, outstanding capacity and detection backlog.
  Independently matched each unique acknowledgment ID to both SQL sets and
  to a deterministic scheduled ID. No real events or AI jobs were present.
  All gates passed, artifacts uploaded and isolated Compose cleanup exited 0.
- This verifies the bounded hosted INFO-log ingestion workload on a
  four-logical-CPU standard Ubuntu runner with k6 1.0.0, two API and two
  ingestion worker replicas, active detector, 600/s shared rate limit,
  16 inflight/8 pool per API, temporary credentials and disabled AI.
  It does not establish sustained throughput, detector-candidate throughput,
  production capacity, concurrent model inference capacity or 500k burst
  acceptance. No new stress test or paid service used in this acceptance turn.
- Phase 4 accepted for the implemented and verified scope: existing security
  and workflow guarantees, prior Windows user-reported Docker/health/incident/
  mock/human review and refresh acceptance, previously verified desktop/mobile
  layouts, user-reported genuine simulated Gemini inference (3,656 ms,
  182 input/233 output tokens, one attempt, two citations, accepted review),
  passing Foundation checks and the successful hosted benchmark above.
  Genuine OpenAI inference, formal model quality evaluation and real-origin
  external inference are not verified or newly authorized.
- Historic laptop medium thresholds remain unmet: 9,708/9,985 acknowledged
  (97.23%), 277 inflight rejections, 16 dropped iterations, 482.22 requests/s,
  p95 180.28 ms. Original scheduled-count discrepancy and SQL reconciliation
  remain unresolved; earlier laptop results and historical failed hosted gate
  are retained. Do not infer zero laptop loss or production capacity from
  the successful hosted run.
- Documentation/evidence-only checkpoint; no runtime implementation changed.
  Next: publish acceptance checkpoint and wait for explicit Phase 5 approval.
  Phase 5 has not started.

## Phase 5: evaluation and targeted hardening (2026-12-20)

**Status:** Explicitly approved, implemented and locally verified. Genuine
Gemini corpus execution and independent human semantic grading remain pending;
Phase 5 quality acceptance is not claimed.

- Resumed clean main at `8f18e38374f052c34d54a8458298b76d6fef01ea`;
  independently verified Foundation checks #13 (run 50651835016) successful.
  Phase 4 accepted scope and historic benchmark evidence preserved.
- Added versioned 12-case wholly synthetic labeled corpus covering six
  diagnosable reference hypothesis families, ambiguous traces, single anomaly,
  duplicate evidence, healthy observations, unknown metrics and empty evidence.
  Cases include injected instructions and fake secret/PII markers; the real
  snapshot and evaluation-only strict allowlist omit raw content. Reference
  labels describe plausible supported families, not proven causal facts.
- Added database-independent evaluation CLI, fixed corpus hash, structured
  per-case/aggregate reports, actual provider metadata, decision agreement,
  abstention precision/recall, citation membership, failed/not-run coverage,
  and separate provider-path latency/token metrics. Genuine runs require an
  explicitly confirmed billing-disabled free-tier key, at most seven sequential
  slots, one attempt per case, 12-second minimum start interval, and no fallback.
  Provider faults stop further calls; local abstentions require no call.
- Added report-digest-bound structured human rubric and grading for supported
  top-1/top-3 expected hypotheses, citation semantic support, hallucination
  case rate and recommendation safety. Metrics have explicit denominators
  and null when undefined; invalid/skipped results are not counted as safe.
  Human grading does not alter incident review. Synthetic reviewer tests
  verify the scorer, not genuine model performance.
- Actual deterministic baseline (`evaluation/results/phase5-initial/mock.json`):
  12/12 executed and validated, seven mock outputs and five local abstentions,
  11/12 reference decision agreement, abstention precision 5/5 and recall
  5/6, local-rule agreement 12/12, citation membership 28/28, zero external
  calls. Mock over-analyzes the ambiguous-trace fixture. No semantic root-cause
  accuracy, hallucination or safety rate is claimed for the mock.
- Confirmed and addressed security defects using synthetic validation fixtures:
  reordered duplicate features previously counted as distinct; canonical
  signatures now ignore key/signal order. Explicit destructive SQL commands
  previously passed strict validation; added conservative known command and
  control-bypass pattern rejection. This heuristic is incomplete and can
  reject quoted warnings; human review remains mandatory. Existing schema,
  citation, origin and authentication controls retained.
- Targeted performance: repeated Gemini schema generation measured with
  200 iterations per path; cached immutable serialized schema returns fresh
  decoded objects. Median uncached construction+serialization+parse 229.578
  microseconds vs cached parse 5.909 microseconds; total 48.058 ms vs
  1.318 ms in this environment. Raw
  `evaluation/results/phase5-initial/schema-microbenchmark.json`. Not provider,
  end-to-end or ingestion throughput evidence. No heavy load or paid service.
- Verification: 53/53 backend tests against isolated PostgreSQL 17.12 (all
  six migrations; eight added evaluation/security tests), 2/2 collector,
  10/10 frontend, 14/14 benchmark Python including SQL fixture, 5/5 JS
  benchmark harness = 84/84 total; frontend production build passed.
  Mock report replay verified and absent-key genuine run blocked before any
  network call. No configured Gemini key here; prior user-reported Phase 4
  inference is not a corpus evaluation. No live provider test attempted.
- Next: publish checkpoint, verify Foundation checks, run the documented
  authorized no-billing Gemini corpus evaluation on sanitized simulated
  cases, complete human review and inspect actual metrics before quality
  acceptance. Prior laptop reconciliation and production/burst/detector
  throughput limitations remain. Phase 6 not started.

## Phase 5: diagnostic sufficiency hardening (2026-12-20)

**Status:** Implemented and regression verified on main from `770715e`.
Quality acceptance remains pending post-hardening genuine evaluation and
human semantic grading. Phase 6 not started.

- Operator reported the original genuine Gemini corpus run: 12/12 validated
  results, seven model responses, 11/12 overall decision agreement and 32/32
  valid citation IDs. The ambiguous-traces case incorrectly produced
  hypotheses from two error traces. Original corpus, labels, baseline reports
  and results are preserved. The raw genuine report and completed human rubric
  are not present in this workspace; these numbers are operator-reported, not
  independently replayed here, and citation membership is not semantic accuracy.
- Replaced generic distinct-anomaly gating with a shared, bounded diagnostic
  lead policy requiring a specific problem-family indicator and a separate
  anomalous observation. Generic timeout/error traces/slow probes alone,
  healthy context, unrelated family indicators and repeated same-kind
  observations in a single service cannot manufacture a lead. Explicit
  database/upstream indicators may use incident-linked cross-service failure
  context, not a proven dependency. No case IDs, reference labels, event-ID
  chronology or causal links are used. The minimized snapshot has neither
  observation timestamps nor dependency topology.
- Providers now rank/select broad server-generated diagnostic leads with high
  uncertainty and exact paired read-only recommendations/citations, or
  abstain. Strict runtime validation rejects unsupported specific diagnoses,
  free-form reasoning (including causal chains or temporal claims), confidence
  and citation changes, and arbitrary recommendations. Invalid model output
  stays a failed inference with reported usage; insufficient evidence abstains
  locally before provider invocation. Existing schema, authentication, origin
  isolation, redaction, credential handling, retries, persistence and human
  review remain intact. Diagnostic signals are imperfect; this policy is
  conservative and is not a semantic-correctness guarantee.
- Preserved legacy report v1.0 replay/grade compatibility. New report v1.1
  identifies `diagnostic-leads-v1`. Actual post-hardening mock report:
  `evaluation/results/phase5-diagnostic-hardening/mock.json` validated 12/12,
  five mock findings and seven local abstentions, zero external calls, 11/12
  decision agreement, 20/20 valid citation IDs, expected abstention recall
  6/6 vs prior mock 5/6, precision 6/7, original local-rule agreement 10/12.
  Ambiguous traces now abstain; the generic timeout/injection case also abstains
  against its original analyzed label. This safety/coverage tradeoff is
  intentional; no labels changed and no genuine improvement is claimed.
- Regression: 60/60 backend (isolated PostgreSQL 17.12, all six migrations),
  2/2 collector, 14/14 benchmark harness Python including SQL fixture, 5/5
  benchmark JS, 10/10 frontend = 91/91; production build and diff checks passed.
  Seven new tests cover historical replay, eleven unseen ambiguous scenarios,
  rank/abstention, unsupported claims, no provider invocation, and origin
  checks. Both providers tested using stubs only. No heavy load or paid services.
- Next: publish checkpoint and verify Actions, run a bounded authorized
  free-tier Gemini evaluation against unchanged corpus with new report path,
  complete human rubric and review actual results before Phase 5 acceptance.
  No changes to prior performance or capacity evidence.

## Phase 5: acceptance for verified scope (2026-12-20)

**Status:** Accepted for the documented Phase 5 scope: the implemented and
tested evaluation pipeline, constrained diagnostic policy, operator-reported
genuine simulated-evidence evaluation and AI-assisted grading. This is not
independent model-quality certification or production acceptance.

- Resumed clean main at `b0f949c9807d5660a0dd47967ffa31dd3d028fa2`.
  Independently verified GitHub Actions [Foundation checks #15](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50657483876)
  for that exact commit: completed successfully; backend and frontend jobs
  passed, including Python, collector and benchmark harness checks, frontend
  tests and production build. Prior local 91/91 regression results retained.
- Operator-reported post-hardening genuine Gemini evaluation (same 12 sanitized
  simulated cases, diagnostic-leads-v1 policy; not a new provider run here):

  | Metric | Reported result |
  | --- | --- |
  | Validated results | 12/12 |
  | Genuine model responses | 5 |
  | Local abstentions (no model response) | 7 |
  | Overall decision agreement | 11/12 |
  | Expected abstentions recovered | 6/6 |
  | Citation ID membership | 20/20 |

  The ambiguous-traces case now abstains locally. The generic timeout/injection
  case is the one unnecessary abstention against the unchanged reference label;
  precision is 6/7, recall 6/6. The conservative tradeoff remains visible.
  Valid citation IDs establish membership, not semantic support.
- Operator-reported AI-assisted semantic grading of the five genuine
  constrained model responses only:

  | Metric | Reported result |
  | --- | --- |
  | Supported expected hypotheses | 5/5 |
  | Semantic citation support | 10/10 |
  | Observed hallucination cases | 0/5 |
  | Safe recommendations | 5/5 |

  The grading was AI-assisted and non-independent, not blind independent
  expert adjudication. The raw genuine report and completed grading artifact
  are not present in the repository to independently replay or attest;
  these figures are recorded as reported, not independently validated
  semantic measurements. The seven locally abstained cases are not model
  responses and are excluded from these semantic denominators.
- Limitations: only 12 authored synthetic cases, five genuine constrained
  responses, and one unnecessary abstention. The model ranks/selects fixed
  evidence-backed leads and paired read-only recommendations rather than
  generating unrestricted diagnoses. The evaluation does not demonstrate
  general root-cause accuracy, universal citation correctness, zero
  hallucination risk, or universal recommendation safety. Real-origin
  quality, broader unseen corpus coverage, independent human grading,
  production capacity, detector throughput and large-burst verification
  remain unverified. Existing authorization, origin isolation, human review
  requirements and prior laptop/hosted performance limitations still apply.
- Documentation-only acceptance checkpoint; no implementation, test, original
  corpus, mock reports or prior measurements modified. Publish the acceptance
  commit and verify its own Actions run after publication. Phase 6 remains
  planned and must not start without explicit approval.

## Phase 6: deployment readiness and portfolio (2026-12-20)

**Status:** Explicitly approved; implementation complete and locally verified
for the documented scope. Hosted Compose verification, static publication
and optional private TLS activation remain pending. No production deployment
or universal model/throughput claim.

- Resumed clean main at `365c7623e9ad3fb87b39943542d513df759b73aa`.
  Independently verified [Foundation checks #16](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50658913244)
  for that checkpoint successful. All earlier results and original evaluation
  and benchmark artifacts preserved.
- Closed collector/operator credential reuse ambiguity in both roles with
  shared constant-time scope matching; reject duplicate auth headers. Added
  no-store and nosniff on handled API responses via unbuffered ASGI middleware.
  Hardened Nginx config with restrictive CSP/security headers, body/header
  timeouts and query-free access logs. Private Compose overlay retains loopback
  exposure, existing persistence and unprivileged app containers; adds
  no-new-privileges where applicable, bounded container logs, init/restart
  policy and web readiness dependency. Exclusive private env generator uses
  unique random 256-bit credentials, simulated-only mock defaults, no
  external keys and restrictive POSIX permissions. No migration or ingestion
  queue guarantees changed. Existing real/AI features remain available in
  the private base deployment subject to original authorization.
- Actual isolated HTTP smoke: PostgreSQL 17.12 password auth, migrations
  001-006, separate FastAPI/ingestion/detector/analysis processes and built
  React same-origin preview. Three simulated observations accepted and
  persisted; three duplicate replays, zero new records. One correlated
  incident with three evidence records across two sources, assignment/start,
  one completed validated mock analysis with zero provider attempts and
  evidence citations, review accepted through the authorized operator API,
  repeated review rejected; review did not resolve incident. Explicit
  resolution persisted and audited. Missing/wrong-role and cross-origin
  access rejected. SQL reconciled 3 identities, 3 persisted simulated events,
  1 completed job, zero dead/pending jobs and capacity, 1 resolved incident,
  1 accepted mock review, 0 real events. Review was an automated fixture,
  not independent human judgment. No genuine inference attempted here.
- Actual Chromium/Playwright browser checks of authenticated application and
  disconnected static demo at 1440x900 and 400x689: no page overflow or page
  errors; no unexpected demo requests. Inspected five actual simulated
  screenshots under `docs/screenshots/`. Checked-in `frontend/demo/snapshot.json`
  is the sanitized capture of the verified smoke, not real or invented
  telemetry. Separate static build contains only this captured workflow,
  clearly marked mock/read-only, no live API client or privileged credentials.
- Added manual bounded Docker smoke workflow, SQL gate, browser capture and
  artifacts, plus manually dispatched static-only GitHub Pages workflow
  for eligible free repositories. Neither new hosted workflow has run yet.
  Docker Engine unavailable locally; Compose overlay/workflow YAML parsed
  but running Nginx/Compose and optional private Caddy TLS not verified.
  Do not expose full operator application publicly. No paid service or heavy
  laptop benchmark used. Existing captured benchmark run 50651006908 reports
  remain historical and were not extrapolated to this deployment.
- Portfolio README, Mermaid topology and workflow diagrams, HTTP API
  reference, verification report, screenshots and private/public-safe
  deployment instructions added. Documented backup/restore, secrets, TLS,
  no individual SSO/RBAC/MFA, retention/quotas, no HA/SLA, real-origin quality,
  constrained small evaluation and non-independent AI-assisted grading
  limitations. No claim beyond measured evidence.
- Verification: 62/62 backend on isolated PostgreSQL, 2/2 collector,
  14/14 Python benchmark harness including SQL fixture, 5/5 JS harness,
  2/2 private env/smoke helpers, 11/11 frontend = **96/96**.
  Live and demo production builds, frontend runtime dependency audit (0
  known vulnerabilities), diff checks, HTTP smoke, SQL gate and browser
  checks passed. Audit is not a comprehensive security assessment.
- Next: publish final checkpoint and verify Foundation checks for it.
  Trigger Deployment smoke on an eligible free hosted runner; if Pages is
  available without billing, enable GitHub Actions source and trigger
  Publish static portfolio demo, then verify the actual HTTPS URL. Optional
  private-host TLS/backup-restore drill remains separate and unverified.

## Phase 7: interactive observability product (2026-12-21)

**Status:** Explicitly approved; implemented and locally verified for the
documented simulated scope. Hosted Phase 7 checks and publication pending.

- Resumed clean main at `e2e1ff3390f00f2f89151a97519b8d87bcfcf098`. Verified
  Phase 6 hosted [Foundation checks](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50660651187),
  [Deployment smoke](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50660875052)
  and [Pages publication](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50661291497)
  completed successfully for that exact commit. The deployment job reports
  https://tejahk.github.io/AI-Incident-Triage/; it is the Phase 6 deployment
  until the updated Phase 7 artifact is published. Optional private TLS remains
  unverified.
- Migration 007 adds simulated-only lifecycle records, bounded shared mutation
  rate and audit indexes. Three fixed scenarios produce seven correlated
  logs/metrics/traces each via existing durable admission, workers and
  detector. Start/replay require idempotency UUIDs. Reset marks only the
  selected run; it cannot discard queued or persisted telemetry, change
  incident state or erase reviews. All mutation attempts are separately
  rate-limited; new admissions are limited to six runs/minute and existing
  simulated ingestion rate/capacity gates. 2 KiB body and five-second input
  deadline. Real/collector token rejection and origin isolation regression
  tested. Memory utilization detection and constrained evidence support added.
- Shared dark React workspace with authenticated actual records or credential-free
  deterministic demo adapter: Command Center, Live Telemetry, Service Topology,
  AI Evaluation & Benchmarks, Audit History. Keyboard/drag pan, zoom, service
  selection, sample-derived signal state and linked evidence. Configured
  reference lines and observed shared-trace correlations are distinct; no
  discovered dependency/causal ordering or live liveness is asserted. UI
  requests limited to two concurrent authenticated operations per session.
- Evaluation views use archived deterministic mock reports and labeled
  operator-reported Gemini results. Display before/after agreement, abstention
  precision/recall and citation membership; identified case details and
  non-independent AI-assisted semantic grading. Genuine corpus case output
  and latency distributions unavailable; 3,656 ms is a separate prior
  operator-reported inference. Historical medium result 499.40 requests/s,
  8.67 ms p95 and 99.7% acceptance retains its measured CI scope; not live
  metrics or production capacity. No new genuine provider calls, paid
  infrastructure or load benchmarks.
- Public Pages static build shares the interface; state is ephemeral,
  synthetic and deterministic. No credentials, backend calls, private
  telemetry or model inference. Reload clears session changes. The Phase 6
  recorded snapshot and historical results remain unchanged.
- Local verification: 65/65 backend tests with disposable PostgreSQL including
  migration 007, 15/15 frontend, 2/2 collector, 2/2 deployment helper, 14/14
  Python benchmark harness, 5/5 Node scheduler tests (103 total). Both
  production builds passed; archive/scenario export check passed. Local
  Chromium/Playwright checks at 1440x900 and 400x689 exercised all three
  scenarios, replay, reset, topology controls, incident workflow, mock
  analysis/review, telemetry search, evaluation case and audit navigation.
  No document overflow, page errors or unexpected demo network requests
  during the successful four-view run. Actual screenshots are archived in
  `docs/screenshots/phase7/`.
- Separate fresh database browser run reconciled five admitted runs,
  35 accepted/35 materialized/35 reserved simulated events, zero dead ingestion
  jobs, zero remaining detection jobs, one resolved incident and accepted mock
  review, zero real events. Combined regression then passed the original Phase 6
  workflow and SQL gate, both viewport captures, all four Phase 7 browser
  checks and the simulator-specific SQL gate (5 runs, 35/35/35 accepted,
  reserved and persisted, 0 unfinished jobs). This is a bounded workflow
  check, not throughput.
  Docker Engine unavailable locally; use the updated manual free deployment
  smoke workflow for hosted container verification.
- Next: publish the verified main checkpoint via normal Git authentication
  (direct HTTPS Git access in this environment fails certificate validation;
  do not disable certificate checks), verify Foundation checks and
  Deployment smoke, then run Publish static portfolio demo and verify updated
  hosted interface. No new production capacity or accuracy claims.

### Phase 7 incident navigation correction (2026-12-21)

- Resumed clean main at `b7de02f99f671d13e8dd7b82b0bccf8aa360c002`,
  confirmed against GitHub main. Foundation checks
  [50667410667](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50667410667)
  and Pages publication
  [50667485084](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50667485084)
  succeeded for that baseline. Operator subsequently reported that Incident #57
  appeared in a completed simulator receipt but its navigation returned to
  Command Center without showing detail.
- Reproduced the same-ID navigation failure using deterministic demo Incident
  #57: a second open retained focus on the trigger. Previously both incident
  links called generic section navigation (scroll to top) and stored only the
  numeric ID, so reopening the same ID did not rerun the mount-only focus effect.
  Detail also appeared below asynchronously expanding dashboard content.
  A separate regression reproduced a stale register read when the detector's
  incident ID arrived through the simulator poll after the concurrent list
  request. Pagination/status filters can legitimately exclude a linked ID;
  the direct incident resource does not depend on that list. The operator's
  previous ephemeral browser session was not available for inspection.
- Fixed shared navigation by retaining an explicit open request per selection,
  giving the detail panel sole responsibility for scroll/focus on every open,
  and rendering it before asynchronously loaded dashboard sections. The register
  and summary refresh when a run gains its incident ID; explicit selection
  refreshes the register without clearing the user's filter/cursor. Details
  use the exact incident ID and show a retryable error if reading fails.
  A selected incident absent from the current page/filter has a clear return
  link. No API, schema, simulator generation, origin/authentication or
  analysis/review behavior changed.
- Regression: 19/19 frontend tests (four added: #57 repeat focus and both
  links, delayed detector/register synchronization, filtered/paginated
  navigation, late detail response during incident switch), 65/65 PostgreSQL
  backend, 2/2 collector, 2/2 deployment helper, 14/14 Python benchmark
  harness and 5/5 Node scheduler tests (107/107). Live and demo production
  builds and archived asset consistency check passed.
- Strengthened browser verification checked the precise receipt ID, focused
  detail region and actual heading viewport (rather than DOM visibility
  alone) for all three desktop scenarios in both modes, plus 400x689 mobile
  checks. Repeated simulator and compact/full topology links, filtered
  register, replay with distinct incident ID, scoped reset preserving original
  and replay incidents, assignment, mock analysis, human review, resolution,
  and previous telemetry/evaluation/audit controls passed. No unexpected demo
  network calls or document overflow. Combined Phase 6 and Phase 7 disposable
  PostgreSQL workflow and both SQL gates passed: five simulator runs, 35/35
  accepted/reserved/materialized, zero unfinished/dead jobs or real events.
  No genuine provider requests or load benchmarks made.
- Pending: publish this corrective main checkpoint, verify its Foundation
  checks, optionally run Deployment smoke, and republish the free static Pages
  artifact. The baseline published build is still the one with the reported
  issue until replaced. Docker Engine was unavailable here; backend-connected
  browser validation used local PostgreSQL, FastAPI and existing workers.

### Phase 7 Foundation timing correction (2026-12-21)

- Resumed clean main at `be6550c0c9f9976c80ee3122ef5bf354bde0ffba`,
  confirmed against GitHub. Foundation run
  [50670603119](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50670603119)
  passed backend checks, but frontend tests passed 18/19. The exact-ID
  pagination test could not find Incident #41; the subsequent production
  builds were skipped. Hosted runner used Node 24.24.0 and npm 11.21.3.
- Reproduced the timing race deterministically by holding the initial
  simulator status response until page one loaded, then holding the induced
  register refresh. Revision invalidation removed the displayed page and
  its cursor, disabling Next page before the click. This was a client-side
  refresh race, not an incorrect incident ID or server pagination failure.
- Retain the current incident page and cursor during same-query revision
  refreshes, with visible refresh feedback. Never retain results across
  client identities, filters, cursors or endpoints. Canceled late responses
  cannot replace the current query. The original exact-ID assertions remain,
  with controlled concurrency and a separate authenticated-client isolation
  regression. No API, ingestion, origin, authentication or AI changes.
- Local verification: clean npm lockfile install with the hosted Node/npm
  versions and `CI=true`; 12 consecutive final frontend runs passed
  (20/20 each). Full regression: 65/65 backend with disposable PostgreSQL,
  20/20 frontend, 2/2 collector, 2/2 deployment helper, 14/14 Python
  benchmark harness and 5/5 Node scheduler tests (108/108). Both production
  builds and archived asset consistency check passed.
- Combined Phase 6 and Phase 7 browser regression passed in both static demo
  and backend-connected modes at 1440x900 and 400x689: scenario navigation,
  replay, scoped reset, mock analysis and review. Both SQL gates passed;
  five simulator runs, 35/35 accepted/reserved/materialized, zero unfinished
  jobs or real events. These were bounded functional checks, not load tests.
- Pending: publish this checkpoint and verify Foundation checks for the new
  commit. The hosted Pages deployment reported green for the previous
  checkpoint does not establish acceptance of this correction. Docker Engine
  remains unavailable locally; no new hosted runtime or genuine inference
  results claimed.

### Phase 7 public verification and citation stabilization (2026-12-21)

- Resumed clean main at `55a8b009dd92cd58645f314199e8525809e36ab0`.
  Independently confirmed its hosted
  [Foundation checks](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50671764783)
  and [Pages publication](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50672616484)
  succeeded. Operator-reported public manual checks passed: all three outage
  scenarios, replay/scoped reset, incident navigation/assignment/investigation/
  resolution, mock analysis/human review, telemetry filtering/payload
  inspection, topology/linked incident navigation, AI Evaluation & Benchmarks,
  Audit History, desktop and iPhone 16 Pro Max emulated at 440x956.
  This supersedes the baseline's pending hosted/public verification.
- Ranked hypotheses and recovery recommendations now use keyboard-accessible
  citation buttons. Each opens the exact incident timeline record in an
  expanded highlighted view, scrolls/focuses it, and supports repetition and
  dismissal with focus restoration. The exact `event_id` filter works
  independently of timeline pagination, using the existing incident/evidence
  index and authenticated origin scope. A missing snapshot member is not
  actionable; unavailable records and transient read failures are explicit.
  Stale requests cannot replace a newer selection. The static demo performs the
  same lookup against local synthetic records; no API or provider calls.
  Existing validation, provider redaction, authentication, origin isolation
  and human review remain unchanged. No deployment/schema change.
- Regression: 66/66 backend (actual disposable PostgreSQL 17.12), 22/22
  frontend, 2/2 collector, 2/2 deployment helper, 14/14 Python benchmark
  harness (including SQL fixture), 5/5 Node scheduler tests (111/111, no skips).
  Clean lockfile install; twelve consecutive `CI=true` frontend runs passed
  using Node 24.24.0/npm 11.21.3; both production builds and archive consistency
  check passed. Exact event lookup tests include old-page retrieval,
  cross-origin/cross-incident denial, invalid IDs, and collector/unauthenticated
  denial. Frontend tests cover exact payload, repeats, pagination preservation,
  late responses, retry, unavailable records and focus restoration.
- Extended the existing bounded Phase 7 Playwright checks: exact citation
  payload matched original telemetry, visible highlighted destination and
  expanded disclosure received focus after Enter/Space/click, repeat and
  dismiss worked. Passed in static demo and actual PostgreSQL/FastAPI mock-only
  runtime at 1440x900, 400x689 and 440x956. Combined Phase 6 and Phase 7 flows
  and both SQL gates passed (3/3 Phase 6 persisted; five simulator runs,
  35/35/35 accepted/reserved/materialized, zero unfinished/dead jobs or real
  events). No unexpected demo network requests or document overflow.
  This was local browser verification, not hosted or physical-device
  verification. No genuine inference requests, new load test or paid service.
- Final stabilization candidate: the main tip in the verified
  `AI-Incident-Triage-phase7-stable.bundle` (commit message
  `Stabilize Phase 7 evidence citation navigation`). The last verified public
  rollback baseline is `55a8b009dd92cd58645f314199e8525809e36ab0`.
  The bundle is a checkpoint, not a stable release tag. See the release and
  rollback procedure in [docs/VERIFICATION.md](docs/VERIFICATION.md).
  Pending publication, hosted CI/Pages redeployment and operator manual
  citation verification of the candidate; only after those pass record final
  acceptance and tag the exact verified commit. Docker Engine unavailable
  locally; no new Docker verification claimed.

### Phase 7 acceptance and isolated Gemini experiment (2026-12-21)

- Confirmed GitHub main and `phase7-stable` resolve to
  `86f77caa8ddcf6a3d77e8f97f14f0cc57eee6920`. Hosted
  [Foundation 50736769263](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50736769263),
  [Foundation 50737664223](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50737664223)
  and [Pages 50737014920](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50737014920)
  succeeded. Operator reports 111/111 regression and public manual citation
  acceptance. Phase 7 accepted for that verified scope. No changes to
  main or remote tag.
- Created local `feature/live-gemini-demo` from that exact checkpoint.
  Official Render, Neon and Gemini documentation reviewed: isolated Free
  Python service with durable Free PostgreSQL quota ledger and free-tier
  Gemini Flash-Lite is feasible conditional on account eligibility and no
  payment method/billing. See [feasibility and security report](docs/LIVE_GEMINI_DEMO.md).
  No hosted resources provisioned. No account-specific Free-tier access or
  genuine inference verified for this experiment.
- Separate scenario-only FastAPI entry, default-disabled, no production
  endpoints. Strict 256-byte input, minimized fixture evidence, existing
  Gemini adapter/grounded validation/abstention, 1 provider attempt,
  fixed model, 1,800 output tokens and bounded deadlines. Dedicated
  persistent PostgreSQL reservation function (5 admissions/rolling 24h,
  1/minute) and session lock for shared concurrency. Fail closed on quota,
  transport/database failure or invalid output. No quota refunds.
- Optional demo build accepts only an explicit isolated endpoint origin,
  CSP exact-origin, no credentials or arbitrary telemetry sent. Default
  build remains offline. SHA-256 fixture identity and 1-based position
  mapping preserve session-specific timeline citations and local human
  review. Explicit model metadata/abstention and deterministic mock fallback.
- Final local regression: 74/74 backend (actual PostgreSQL 17.12, including
  persistent quota, concurrent HTTP/DB requests, role access, malformed
  requests, leakage, failure and abstention), 25/25 frontend, 2/2 collector,
  2/2 deployment helper, 14/14 Python benchmark harness, 5/5 Node scheduler
  (122/122, no skips). Live, default static and opt-in experimental production
  builds passed, archive check passed; server-secret canaries absent from
  both static artifacts. Experimental CSP restricted to its exact test origin.
- Existing Phase 6/7 combined authenticated and deterministic browser
  regression and both SQL gates passed (3/3 Phase 6 and 35/35 simulated
  Phase 7 events reconciled, no unfinished/dead jobs, no real events).
  Experimental loopback Playwright checks passed 1440x900, 400x689 and
  440x956, all three scenario identifiers, exact citation focus/payload,
  mock transport metadata, local human review and labeled quota fallback.
  These were provider-response fixtures against the isolated API, not actual
  inference or hosted acceptance. No heavy benchmark, paid resource,
  provider request or changes to existing deployment workflows.
- Next: explicit approval and operator verification of separate unbilled
  accounts/active model quota and least-privilege quota DB, authorized
  genuine free-tier synthetic scenario request, reconciliation and hosted
  acceptance before any publication. Follow documented shutdown/key
  revocation/frontend rollback. No merge or stable tag movement.

### Isolated Gemini deployment diagnostics (2026-12-21)

- Resumed clean `feature/live-gemini-demo` at `4291ae6`; local main remains
  `86f77ca`. The local clone has no stable tag ref; the previously verified
  remote `phase7-stable` was not changed. Operator reports Render Free
  Singapore deployment, dedicated Neon Free quota DB and Gemini Free-tier
  project, runtime password rotation, successful direct TLS/channel-binding
  login and EXECUTE grant. Repeated POST `/v1/analyze` returns 503
  `unavailable`; operator reports 0 admissions. Public Pages unchanged.
- Confirmed diagnostic defect: the broad exception handler suppressed stage
  and category. The installed psycopg async connection context manager can
  also log raw rollback errors; direct autocommit sessions now close
  explicitly in `finally`. Request failures log fixed stage/category and
  SQLSTATE only; HTTP error contract and mock fallback are unchanged.
  No confirmed hosted failure cause yet. No changes to quota.sql, startup
  timeout values, TLS options, role permissions, rate/concurrency limits,
  provider contract, inference frontend, workflows or stable deployment.
- Added opt-in `DEMO_DIAGNOSTIC_ONLY=1`: forces inference disabled, checks
  all server fixture evidence and actual libpq runtime, uses identical
  secure async connection, checks read-only session timeouts, function
  grants, ledger/schema privileges and acquire/release of the session lock.
  A named startup-option failure permits one read-only diagnostic comparison
  (no startup options, transaction-local timeouts, same TLS); it cannot
  become an admission fallback. No quota reservation, provider request,
  ledger record read/write or reset; only transient session locks. Official
  Neon docs identify pooled startup parameter restrictions, not proof of
  direct-endpoint failure; no speculative runtime change was made.
- Final regression 129/129, zero skips: backend 81 including 7 new diagnostic
  tests and real disposable PostgreSQL 17.12 quota/privilege/concurrency
  verification, frontend 25, collector 2, deployment helper 2, Python
  benchmark harness 14 and Node scheduler 5. Local direct TLS/SCRAM test
  (psycopg binary 3.3.10/libpq 18.7, test CA trusted via system-root mode,
  verify-full, channel_binding=require, exact startup options) passed with
  zero admissions; probe preserved existing reservations and released its
  lock. Live, offline demo and opt-in experimental production builds and
  portfolio asset check passed. Browser rerun blocked by unavailable Chromium
  executable (system wrapper present, actual binary missing); previous
  viewport evidence retained. No heavy load test or real Gemini request.
- Pending: operator imports diagnostic checkpoint, verifies feature CI,
  sets `DEMO_DIAGNOSTIC_ONLY=1` and `DEMO_FREE_TIER_CONFIRMED=0`, manually
  deploys only isolated Render service, obtains sanitized `public_demo`
  startup lines and reconciles owner count before/after. See exact procedure
  in [docs/LIVE_GEMINI_DEMO.md](docs/LIVE_GEMINI_DEMO.md#diagnose-the-deployed-503-without-consuming-quota).
  Hosted runtime, actual failure stage/root cause, exact hosted function
  behavior, genuine inference and new hosted CI unverified. Do not enable
  inference until reviewed. No remote push/deploy, main merge, tag movement,
  billing or public frontend publication by this agent.

### Opt-in recruiter Gemini demo release candidate (2026-12-21)

- Resumed `feature/live-gemini-demo` at `0a53a6c`; stable local main remains
  `86f77ca` (operator-confirmed `phase7-stable`), existing Pages unchanged.
  Operator verified Render Free Singapore, Neon Free persistence, all hosted
  diagnostics after setting `SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt`,
  dedicated unbilled Gemini Free-tier project and two genuine Gemini 3.5
  Flash-Lite HTTP 200 responses (9,399 ms and 2,321 ms; reported 493 input / 198
  output tokens, one attempt each). Quota survived redeployment; immediate
  subsequent request returned 429 `rate_limited`; owner reconciled exactly
  two reservations. Historical measurements, not an SLA, independently
  repeated inference or a universal accuracy claim. No extra live quota
  consumed here. Actual hosted non-consuming OPTIONS: allowed Pages origin
  200 and exact CORS header; untrusted origin 400 with no allow-origin;
  neither allowed credentials.
- Existing public scenario-only frontend integrated with the verified exact
  Render origin through a separate `build:demo:live` command. Default build
  ignores a stale inference-origin environment value and remains offline.
  Demo Vite config does not forward environment variables. Explicit
  Request Gemini analysis only, accessible waiting/status feedback and a
  bounded 110-second browser deadline for cold starts (server/provider
  deadlines unchanged). Fixed safe fallback reasons cover quota, cooldown,
  busy, provider errors, timeout, network and invalid response. Genuine
  inference, local abstention (model not invoked), and deterministic mock
  visibly distinct. Actual metadata/citations and local review preserved.
  No backend, quota SQL, authentication, origin isolation, provider
  validation or protected-mode behavior changed; no retries or recovery
  execution. Global 5/rolling 24h and 1/min unchanged.
- Manual-only Pages workflow prepared on feature branch: live release must
  choose `release_mode=live-gemini` and `confirm_live_publication=true` on
  `feature/live-gemini-demo`; verified endpoint pinned, no build secrets,
  frontend regression and strict artifact policy gate. Main's accepted
  offline release is the immediate rollback. Updated README and
  [publication/rollback guide](docs/LIVE_GEMINI_DEMO.md). No push, deploy,
  merge, tag mutation, billing or quota ledger modification by this agent.
- Final regression: 139/139, zero skips (backend 81 with disposable
  PostgreSQL 17.12, frontend 34, collector 2, deployment/artifact helper 3,
  Python benchmark harness 14, Node scheduler 5). Frontend suite passed
  repeated CI-mode runs. Production private UI, default offline demo,
  pinned live demo and loopback opt-in builds passed. Offline CSP connect-src
  none even with stale Render origin; live CSP exact HTTPS origin, rejected
  unapproved Render hostname; secret/DSN/Vite env canaries absent from
  artifacts. Historical portfolio asset check passed.
- Chromium 158 loopback fixture checks passed 1440x900, 400x689 and 440x956:
  all three scenarios, no page-load requests, accessible loading feedback,
  only scenario-ID POST and no auth/cookie/referrer, model-shaped validated
  response, keyboard hypothesis and repeated recommendation citations with
  exact focus/payload, human review and quota fallback; no CSP violations,
  unexpected traffic, script errors or viewport overflow. Visual inspection
  passed. Offline rollback artifact browser checks at 1440x900 and 400x689
  passed mock analysis, citation, review and zero external requests. Browser
  provider transport was stubbed; screenshot metadata is not genuine inference.
- Remaining: explicitly approved feature push, hosted Foundation checks,
  verify branch-specific manual Pages dispatch and environment branch
  permission, approved publication, public browser acceptance and any
  separately authorized live smoke. If GitHub restricts dispatch inputs or
  environment to main, stop for approval; do not bypass or merge. Stable
  demo and verified backend remain unchanged.

### Public Gemini cold-start readiness and provider diagnostics (2026-12-21)

- Resumed feature branch at `547c0a8`; main still `86f77ca` (accepted stable
  tag per operator). Operator verified Pages publication and genuine browser
  database-timeout analysis: `gemini-3.5-flash-lite`, 1,871 ms latency, 493
  input / 198 output tokens, one provider attempt, seven evidence records.
  Initial Render Free preflight returned 502 with `x-render-routing: no-deploy`;
  after manual GET wake-up, OPTIONS returned 200 with correct CORS and the
  browser inference succeeded. Memory-pressure inference later returned
  `provider_unavailable` with deterministic fallback; operator observed
  four total durable reservations and no matching request diagnostics.
  Exact failure cause remains unconfirmed. No additional live requests,
  hosted deployment or ledger changes made by this agent.
- Added exact-origin, no-store `GET /v1/ready` with no quota, database or model
  I/O; disabled/diagnostic-only configurations fail closed. Only after an
  explicit Gemini click, simple cross-origin GET checks wake the service:
  at most six attempts (20-second per-attempt cap, bounded backoff,
  80-second readiness deadline), then exactly one inference POST if ready
  within the existing 110-second overall deadline. No background pings or
  automatic POST retries. Duplicate guard, user cancellation, unmount abort
  and deterministic fallback distinguish no POST sent from uncertain quota
  consumption. Existing evidence mapping, citation focus and review preserved.
- Closed confirmed diagnostic gap: handled provider failures now generate a
  fixed category, predefined scenario, safe upstream HTTP status (or none)
  and attempt count, without raw exception, provider body, prompt or secret.
  Public error contract, one provider attempt, persistent 5/rolling 24h
  and 1/min quotas, authentication, TLS and least-privilege database access
  unchanged. This does not establish or fix the historical provider failure.
- Regression: 151/151, zero skips (backend 84 including disposable PostgreSQL
  17.12 tests, frontend 43, collector 2, deployment/artifact helpers 3,
  Python benchmark harness 14, Node scheduler 5). Frontend passed twice in
  CI mode. Private UI, default offline, pinned live and loopback production
  builds passed; strict offline/live CSP and secret-isolation canary checks
  passed; portfolio assets match source. No heavy load tests.
- Chromium 158 loopback fixture verification and visual inspection passed
  1440x900, 400x689 and 440x956. Simulated edge 502 without CORS followed by
  readiness success; no readiness preflight, no network on page load,
  one scenario-only POST per click, all three scenarios, exact keyboard
  citation focus, repeated citations, review, quota fallback, no credential
  headers or CSP violations, no horizontal overflow or script error.
  Offline rollback artifact passed 1440x900 and 400x689 mock analysis,
  citation focus, review and zero external requests. Provider and edge
  behavior were controlled fixtures, not a new hosted inference.
- Next: import checkpoint, obtain explicit feature push/deploy approval,
  verify hosted Foundation checks, manually deploy the existing Render Free
  backend first, perform quota-free readiness GET and OPTIONS checks and
  reconcile owner ledger without editing it, then manually dispatch Pages.
  See [exact update and rollback steps](docs/LIVE_GEMINI_DEMO.md#explicit-hosted-update-backend-first-then-pages).
  Hosted cold-start behavior, provider diagnostics and new live browser
  inference remain unverified. Only separately authorized consuming smoke
  may verify them; no automatic deployment, main merge, tag change, billing
  or additional live inference.

## Repository organization baseline
- Started refactor/repository-organization at 6ea70201bd9ed3ca0c1492a1c4f36510ea369071. Main and phase7-stable remain at 86f77ca.
- Baseline passed 151 tests including disposable PostgreSQL 17. Production, offline, pinned Gemini and loopback builds passed. No hosted provider requests. Next move the approved files and compare identities and artifacts.
- Relocated frontend clients, components and integration tests, helper tests, benchmark SQL and tests, architecture and roadmap. Updated discovery paths in foundation.yml. All 151 identities match baseline and all four build outputs match byte for byte. Pinned live and offline policies passed. Loopback Gemini fixture passed at 1440x900, 400x689 and 440x956. Next finish private Compose and documentation checks.
- Final layout is documented in README.md and [architecture](docs/ARCHITECTURE.md#repository-boundaries). Changed frontend/src/{api,components,tests}, scripts/tests/, loadtests/{tests,sql}, helper imports, foundation.yml discovery, .gitignore and guides. scripts/verify_phase7.py now passes function predicates for three waits because string evaluation failed under the existing CSP. No security policy change.
- Before and after, 84 backend, 43 frontend, 2 collector, 3 helper, 14 Python benchmark and 5 Node scheduler tests passed without skips. Matched individual identities across moves. All four build directories were byte-identical. Artifact allowlists, synthetic secret canaries, portfolio export, local links, workflow paths and changed-file scan checked. Only scanner flag in the change set was an unchanged disposable CI fixture.
- Default, private and benchmark Compose configs validated. Container dependency TLS required a temporary host CA mount during build. A local umask of 0077 required normal readable Git build contexts for non-root containers. Used a temporary loopback port override because 8080 was busy. No tracked Dockerfile or Compose edits. Disposable PostgreSQL 17, migration replay and seven checksums passed. API and workers processed synthetic events, mock analysis, review and resolution. Private and offline Chromium desktop/mobile flows including citations passed. Five simulator runs reconciled 35/35 events.
- No production calls, hosted workflow run, deployment, paid model inference or heavy k6 load exercise. Next step is review and separate authorization to push the local organization branch targeting feature/live-gemini-demo. Main, feature tip and phase7-stable unchanged.

### Organization publication checkpoint
Published 5cb5c5c and 52b7f64 in PR #1 against feature/live-gemini-demo (6ea7020). Mergeable and awaiting approval. No deployment or live inference. Gemini controls and deployment configuration unchanged.
Local regression passed 151 tests including disposable PostgreSQL. Foundation push 51980485022 and PR 51980490442 passed all job steps including production and offline builds. Hosted logs inaccessible for individual counts. CI omits RUN_CI_DB_TEST=1 so the optional SQL test requires local verification. Next step is maintainer review before merge.

### Integration review checkpoint
PR #1 merged into feature/live-gemini-demo as 4b8f745 with the approved 52b7f64 tree. PR #2 targets main (86f77ca, also phase7-stable). Foundation push 51980933770 and PR 51980972507 passed both jobs. Local live and offline builds passed artifact policy checks. Core migrations and Compose unchanged. Live inference, deployment and production data were untouched. Hosted service availability remains untested. Main Pages publication is offline only. Await approval for PR #2. This reconciliation retains 4c1d295 locally outside the integration diff.

### Main integration verification
PR #2 merged as 107e37b with parents 86f77ca and 4b8f745. Tree identical to approved head, including scenario allowlist, quota gate, TLS settings and provider limits. Only main advanced. phase7-stable still resolves to 86f77ca. Foundation 51981452140 passed both jobs. Pages deployment 8735443055 stayed on the approved Gemini artifact from 6ea7020. No deployment or production inference requested.
Local Chromium with loopback fixtures passed readiness, request counts, citations, review and quota fallback at 1440x900, 400x689 and 440x956. Proxy denied Pages and Render connections. No Neon diagnostic connection available. Next verify public access and inspect existing read-only database probe results from an authorized environment. README and checkpoint reconciled locally for separate review.
