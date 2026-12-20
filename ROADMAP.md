# Roadmap

| Phase | Intended scope | Status |
| --- | --- | --- |
| 1 | Git foundation, FastAPI, PostgreSQL, React and TypeScript, Compose, health checks, tests, documentation | Accepted |
| 2 | Telemetry ingestion contract, migrations, normalization and real collector integration | Accepted |
| 2 extension | Durable async ingestion queue, backpressure, workers, pooling, scaling and load-test profiles | Implemented; bounded hosted smoke/small/medium passed; large-scale validation pending |
| 3 | Rule detection, correlation, incident workflows, evidence timelines, authenticated search and operations dashboard | Manual acceptance recorded; hosted INFO-log benchmark passed; detector-candidate performance pending |
| 4 | Evidence-grounded AI assistance, safe failure behavior and human review | Accepted for verified scope; genuine simulated Gemini, CI and bounded hosted benchmarks passed; see PROJECT_STATUS.md for limitations |
| 5 | Evaluation corpus, reproducible quality measurements, performance and security hardening | Accepted for verified scope; Foundation checks passed; operator-reported constrained Gemini evaluation and non-independent AI-assisted grading recorded; see PROJECT_STATUS.md for limitations |
| 6 | Deployment, end-to-end verification and portfolio documentation | Implemented and locally verified; hosted Docker smoke, free static demo publication and optional private TLS verification pending |

Phase 5 is accepted for the documented scope; Phase 6 was explicitly approved and is implemented for the locally verified scope. No public live operator deployment or production acceptance is claimed. Real and simulated telemetry must remain distinguishable; claims about AI effectiveness must be backed by reproducible evaluations.
