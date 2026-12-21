# Roadmap

| Phase | Intended scope | Status |
| --- | --- | --- |
| 1 | Git foundation, FastAPI, PostgreSQL, React and TypeScript, Compose, health checks, tests, documentation | Accepted |
| 2 | Telemetry ingestion contract, migrations, normalization and real collector integration | Accepted |
| 2 extension | Durable async ingestion queue, backpressure, workers, pooling, scaling and load-test profiles | Implemented; bounded hosted smoke/small/medium passed; large-scale validation pending |
| 3 | Rule detection, correlation, incident workflows, evidence timelines, authenticated search and operations dashboard | Manual acceptance recorded; hosted INFO-log benchmark passed; detector-candidate performance pending |
| 4 | Evidence-grounded AI assistance, safe failure behavior and human review | Accepted for verified scope; genuine simulated Gemini, CI and bounded hosted benchmarks passed; see PROJECT_STATUS.md for limitations |
| 5 | Evaluation corpus, reproducible quality measurements, performance and security hardening | Accepted for verified scope; Foundation checks passed; operator-reported constrained Gemini evaluation and non-independent AI-assisted grading recorded; see PROJECT_STATUS.md for limitations |
| 6 | Deployment, end-to-end verification and portfolio documentation | Accepted for verified scope; hosted Docker smoke and static Pages publication passed; optional private TLS pending |
| 7 | Interactive simulator, service topology, evaluation dashboard, unified enterprise UI, deterministic public demo | Accepted for verified scope; 86f77ca tagged phase7-stable; hosted CI/Pages and operator-reported citation verification passed |

Phase 5 is accepted for the documented scope; Phase 6 was explicitly approved and is implemented for the locally verified scope. No public live operator deployment or production acceptance is claimed. Real and simulated telemetry must remain distinguishable; claims about AI effectiveness must be backed by reproducible evaluations.


Phase 7 extends the existing architecture without a live public operator API.
The configured-reference topology is not automatic dependency discovery;
benchmark and evaluation results retain their original scope and limitations.


### Phase 7 public verification and stabilization

Operator-reported public acceptance on `55a8b00`: all three outage scenarios,
replay/scoped reset, incident navigation/assignment/investigation/resolution,
mock analysis/human review, telemetry filtering/payload inspection, topology
and linked incident navigation, AI Evaluation & Benchmarks, Audit History,
desktop and iPhone 16 Pro Max emulation (440x956). Foundation and Pages
publication were independently confirmed for that checkpoint.

Remaining gate: verify the citation stabilization commit's Foundation checks,
republish the static demo, manually verify ranked hypothesis and recovery
recommendation citations (including repeats, keyboard, exact payload and
mobile focus), then record acceptance and tag that exact verified commit.
No genuine public Gemini inference or deployment infrastructure changes are
approved as part of this stabilization.


### Isolated public Gemini experiment (approved development only)

Branch `feature/live-gemini-demo` starts from the accepted Phase 7 tag.
The opt-in isolated inference service and local quota/validation tests are
separate from the stable demo. See [feasibility, security, deployment and
rollback](docs/LIVE_GEMINI_DEMO.md). Account-specific Free-tier authorization,
genuine inference and any hosted publication remain pending explicit
approval/verification. No main merge, stable tag movement or billing.
