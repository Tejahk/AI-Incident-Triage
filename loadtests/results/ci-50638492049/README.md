# Original GitHub Actions performance run 50638492049

Commit: 698a67cd41688876c3ed4ca8922aa00531e6352f.

[Run](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50638492049);
artifact ID 17371416115. The downloaded original ZIP SHA-256 matched GitHub:
`5fc44912c67ad0ea96c9bf40dca7c9863ad564c14ee2949d0ffd9f28c5916256`.

The run, profile, gate, canonical summary and reconciliation JSON files are
unchanged artifact entries. Acknowledgment ID lists are extracted from the
console in recorded order. For both stages the audit ID set, SQL reserved
and materialized sets, and deterministic IDs for every observed zero-based
iteration index matched exactly. The small run included index 1000, the extra
real HTTP submission. The historical failed gate has not been rewritten.

| Stage | Nominal | Actual acknowledged/persisted | Dropped | Accepted loss | Dead jobs | Requests/s | p95 (ms) | Gate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Smoke | 100 | 100/100 | 0 | 0 | 0 | 9.9762 | 4.8816 | Passed |
| Small | 1000 | 1001/1001 | 0 | 0 | 0 | 99.9659 | 4.1515 | Failed (count mismatch) |

Both profiles used simulated INFO logs and disabled AI on a four-logical-CPU
standard GitHub-hosted runner. Medium was not run. These are historical
runner-specific measurements, not capacity certification. No updated benchmark
results are inferred from the accounting fix.
