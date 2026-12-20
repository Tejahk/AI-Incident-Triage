# Local scheduling regression, 2026-12-20

Official k6 v1.0.0 (41b4984b75), isolated PostgreSQL 17.12 (fresh database),
one loopback FastAPI process, one ingestion worker, one detector, disabled AI,
simulated INFO events, randomly generated temporary credentials. Rate limit
600/s, DB pool 8, inflight 16, existing queue defaults. The actual CI ingestion
script ran unchanged; the summary wrapper's output path alone was redirected
to a temporary directory. No Docker/nginx or hosted runner was involved.

Smoke passed before small ran. Both received one extra scheduler invocation,
which returned before any HTTP submission. This is an observed local
accounting regression test, not the hosted CI benchmark or a capacity claim.
Summary and gate JSON are the actual generated reports; SQL reconciliation is
the final snapshot and acknowledgment IDs are extracted from the console.
No medium or larger load was attempted.

| Stage | Raw iterations | Sent/accepted/persisted | Boundary no-op | Drops | Accepted loss | Dead jobs | Requests/s | p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Smoke | 101 | 100/100/100 | 1 | 0 | 0 | 0 | 9.9828 | 4.3954 |
| Small | 1001 | 1000/1000/1000 | 1 | 0 | 0 | 0 | 99.9139 | 3.6647 |

Both gates passed with exact acknowledgment/reservation/materialization ID
equality, no overload or unexpected responses, and all SQL zero-count checks
satisfied.
