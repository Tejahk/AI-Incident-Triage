# Successful GitHub Actions performance run 50651006908

Verified main checkpoint: `6efb6ac3b29296ad1621dc3498c07683ccc8bfd1`.

[Run](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50651006908),
job 156292330670, artifact 17375493571. The downloaded ZIP matched GitHub's
SHA-256 digest:
`9dc51b5f4e95926262866c2d4a2b9b9229f4ccbf130a70db981edbb1ec0fd2e4`.
Foundation checks #12 (50650948198) also passed at the same checkpoint.

The run, profile, gate, canonical summary and reconciliation JSON files are
unchanged artifact entries. Acknowledged-ID lists are extracted from the
console in recorded order. Each gate was independently replayed against the
original summary, console and SQL snapshot; all outputs exactly matched the
saved gates. Every acknowledged ID was unique, within the deterministic
scheduled ID set and exactly matched reserved and materialized IDs.

| Profile | Sent | Accepted/persisted | Acceptance | Overload | Requests/s | Accepted/s | p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Smoke | 100 | 100 | 100% | 0 | 9.98 | 9.98 | 4.39 |
| Small | 1,000 | 1,000 | 100% | 0 | 99.90 | 99.90 | 4.27 |
| Medium | 10,000 | 9,970 | 99.7% | 30 | 499.40 | 497.90 | 8.67 |

All three stages passed. The medium run's 30 rejections were explicitly
classified as inflight_limit; no rejected event was counted as acknowledged.
Each stage had one scheduler boundary no-op (101, 1,001 and 10,001 raw
iterations respectively). The exact planned HTTP submissions were preserved.
Zero dropped iterations, unexpected responses, duplicates, accepted-event
loss, pending/dead/inconsistent jobs, outstanding capacity, detection
backlog, real events and analysis jobs. Cleanup completed successfully.

Standard ubuntu-latest runner with four logical CPUs, k6 1.0.0, two API and two
ingestion worker replicas, active detector, 600/s shared rate limit,
16 inflight/8 pool per API, isolated Docker, simulated INFO logs and disabled
AI. Medium lasted 20 seconds nominally. The result supports only this bounded
test configuration, not sustained or production capacity, incident-candidate
throughput, concurrent genuine inference, the laptop medium result or the
500,000-request burst target. The earlier failed hosted run and laptop
measurements remain unchanged.
