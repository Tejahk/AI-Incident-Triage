# Verification and evidence

## Final-phase workflow smoke

On 2026-12-20, an isolated PostgreSQL 17.12 database with password
authentication, all six migrations, separate FastAPI/ingestion/detector/
analysis processes and a same-origin built React preview passed the bounded
HTTP smoke. This did **not** use Docker or a genuine AI provider.

| Check | Observed result |
| --- | --- |
| Asynchronous acceptance and persisted identity reconciliation | 3/3 (one log, metric and trace) |
| Duplicate synchronous replay | 3 duplicates, 0 new records |
| Correlation | 1 simulated incident, 3 linked records, 2 sources |
| AI | 1 validated mock analysis, 0 provider attempts |
| Review/incident workflow | Assignment, start, accepted review, explicit resolution |
| Isolation | Unauthenticated and wrong-role requests rejected; other-origin incident/analysis/review access denied |
| SQL | 3 identities, 3 persisted events, 1 completed job, 0 outstanding/dead jobs, 0 detection jobs, 1 resolved incident, 1 accepted review, 0 real events |

The review was an automated operator API fixture, not independent human
judgment. It did not change incident state or run recovery actions.
See [actual sanitized captured result](../frontend/demo/snapshot.json) and
[SQL verification](../deploy/smoke-reconcile.sql). This run verifies a single
workflow, not capacity or model accuracy.

### Screenshot evidence

Actual Chromium captures from the isolated application and static demo at
1440x900 and 400x689 viewports (full-page images). There was no document
horizontal overflow, no page errors, and no unexpected demo network requests.
The live register intentionally scrolls its table on small displays.

- [Authenticated incident register (desktop)](screenshots/live-incidents-desktop.png)
- [Authenticated analysis and review (desktop)](screenshots/live-analysis-desktop.png)
- [Authenticated analysis and review (mobile)](screenshots/live-analysis-mobile.png)
- [Static simulated demo (desktop)](screenshots/demo-desktop.png)
- [Static simulated demo (mobile)](screenshots/demo-mobile.png)

## Previously verified bounded performance

[GitHub Actions run 50651006908](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50651006908)
succeeded at commit 6efb6ac. Original reports and SQL/k6 artifacts are
preserved under [loadtests/results/ci-50651006908](../loadtests/results/ci-50651006908/).
All three acceptance gates were previously independently replayed.

| Profile | Submitted | Accepted and persisted | Acceptance | Requests/s | p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Smoke | 100 | 100 | 100% | 9.98 | 4.39 ms |
| Small | 1,000 | 1,000 | 100% | 99.90 | 4.27 ms |
| Medium | 10,000 | 9,970 | 99.7% | 499.40 | 8.67 ms |

Zero accepted-event loss, dropped iterations, dead jobs or remaining backlog
in these runs; 30 medium inflight rejections. Four-logical-CPU hosted runner,
two API and two worker replicas, simulated INFO logs, AI disabled. These
historical results do not benchmark the new deployment overlay or candidate
detection/model processing. No claim of sustained or production throughput,
500,000-request bursts, current-version performance, or guaranteed losslessness.
Historic laptop medium retest (9,708/9,985 accepted, 482.22 req/s, p95 180.28 ms,
277 inflight rejections and 16 dropped iterations) did not meet thresholds and
has unresolved scheduled-count/SQL reconciliation. Prior results are retained
in PROJECT_STATUS.md. No new heavy benchmark was run during Phase 6.

## Genuine model evaluation (operator-reported Phase 5)

Post-hardening sanitized simulated corpus: 12/12 validated outcomes, five
genuine Gemini responses, seven local abstentions, 11/12 decision agreement,
6/6 expected abstentions and 20/20 in-snapshot citation IDs. AI-assisted
non-independent grading of five constrained model responses reported five
supported expected hypotheses, 10/10 semantic citation support, 0/5 observed
hallucination cases and 5/5 safe recommendations. One generic timeout/injection
case unnecessarily abstained against its unchanged label. Raw genuine reports
and grading artifact were not independently replayed here. Limited artificial
case coverage, constrained outputs and non-independent review mean no
general accuracy or safety claim. Independent human grading and real-origin
quality remain unverified.

## Final regression checks

| Suite | Passed |
| --- | ---: |
| Backend with disposable PostgreSQL 17.12 and migrations | 62/62 |
| Collector | 2/2 |
| Python benchmark harness including SQL fixture | 14/14 |
| JS benchmark harness | 5/5 |
| Private deployment helper tests | 2/2 |
| React unit tests including demo snapshot | 11/11 |
| **Total** | **96/96** |

Live and static demo production builds passed. Frontend runtime dependency
audit reported zero known vulnerabilities (registry audit, not a security
certification). A browser binary was obtained in the isolated development
environment, not installed on the user's laptop. Playwright 1.62.0 and
Chromium checked the two viewports; screenshots were visually inspected.
Baseline Phase 5 acceptance commit 365c762's
[Foundation checks #16](https://github.com/Tejahk/AI-Incident-Triage/actions/runs/50658913244)
were independently confirmed successful. The Phase 6 commit's hosted checks
remain pending publication.

## Remaining deployment checks

The new Docker overlay, Nginx headers in a running container, public Pages
publication and optional private Caddy TLS are not verified in this workspace;
Docker Engine is unavailable. Use the bounded manually triggered
[Deployment smoke](../.github/workflows/deployment-smoke.yml) workflow and the
[static Pages workflow](../.github/workflows/portfolio-pages.yml) when free
eligibility is confirmed. No paid infrastructure has been used.

## Phase 7 interactive product verification (2026-12-21)

Phase 6 hosted Foundation checks (50660651187), isolated Deployment smoke
(50660875052), and Pages publication (50661291497) succeeded on e2e1ff3.
The deployed Phase 6 public URL is
[https://tejahk.github.io/AI-Incident-Triage/](https://tejahk.github.io/AI-Incident-Triage/).
Phase 7's new artifact is locally verified, not yet hosted.

| Regression suite | Passed |
| --- | ---: |
| Backend with PostgreSQL integration | 65/65 |
| Frontend | 15/15 |
| Collector | 2/2 |
| Deployment helper | 2/2 |
| Python benchmark harness | 14/14 |
| Node scheduling | 5/5 |
| Total | 103/103 |

Both production builds and archived asset consistency check passed. Actual
browser checks covered private authenticated mock-only runtime and isolated
static demo at desktop 1440x900 and mobile 400x689; the static browser made
no API or external requests. The isolated simulator run reconciled 35/35
accepted events, 35 reserved identities, zero dead ingestion or pending
detection jobs and zero real events, with one resolved incident and accepted
mock review. The combined Phase 6 plus Phase 7 workflow and both SQL gates
also passed on a fresh disposable PostgreSQL instance. No genuine model
call or new load benchmark occurred.

Screenshots: [command center](screenshots/phase7/demo-command-desktop.png),
[topology](screenshots/phase7/live-topology-desktop.png),
[evaluation](screenshots/phase7/demo-evaluation-desktop.png),
[review](screenshots/phase7/live-review-desktop.png),
[mobile](screenshots/phase7/demo-command-mobile.png).
See [deployment instructions](DEPLOYMENT.md) for the reproducible browser
test and simulator SQL gate. Hosted Phase 7 Docker, CI and static deployment
remain pending; optional private TLS and production scale remain unverified.

## Phase 7 stabilization and rollback

The last manually verified public baseline is
`55a8b009dd92cd58645f314199e8525809e36ab0` (Foundation run 50671764783, Pages
run 50672616484). Manual verification is operator-reported; hosted run
conclusions were independently confirmed. The citation stabilization candidate
is the main tip of `AI-Incident-Triage-phase7-stable.bundle`. Use
`git bundle list-heads AI-Incident-Triage-phase7-stable.bundle` to identify its
exact immutable commit before publishing. Local verification is recorded in
[PROJECT_STATUS.md](../PROJECT_STATUS.md).

### Publish and accept

From a clean checkout of main, using the downloaded bundle's actual path:

```powershell
git status --short
git switch main
git pull --ff-only origin main
git bundle verify "$HOME\Downloads\AI-Incident-Triage-phase7-stable.bundle"
git fetch "$HOME\Downloads\AI-Incident-Triage-phase7-stable.bundle" main
git merge --ff-only FETCH_HEAD
git log -1 --oneline
git push origin main
```

Stop on a dirty tree, divergent branch or verification failure. Confirm
Foundation checks succeed for the exact candidate SHA, then dispatch
**Publish static portfolio demo** on main and verify its success for the same SHA.
Open the published demo in a fresh browser session, start an outage, open
its incident and request mock analysis. Click hypothesis and recommendation
citations, compare event IDs/payloads to the original timeline, collapse and
repeat, use Enter/Space and dismiss (focus returns to the citation). Repeat at
desktop and 440x956. Confirm the human review and incident workflows still work.
Backend-connected users must rebuild both API and frontend together for the
additive timeline filter.

Only after successful hosted CI, redeployment and manual verification,
record final acceptance with the run IDs and verified SHA; tag that exact
commit, not a later unverified change:

```powershell
git tag -a phase7-stable VERIFIED_CANDIDATE_SHA -m "Phase 7 verified stable"
git push origin refs/tags/phase7-stable
```

### Rollback

Keep the last verified bundle and baseline. If citation stabilization
regresses after publishing, revert the stabilization commit with a new Git
commit rather than rewriting main. Stop if unrelated later work conflicts.
On a clean, synchronized main:

```powershell
git switch main
git pull --ff-only origin main
git revert VERIFIED_CANDIDATE_SHA
git push origin main
```

Verify Foundation checks and rerun Pages publication on the resulting main;
retest the baseline UI. For backend deployments rebuild API and frontend
from the same rollback checkpoint. No migration was added, so no database
downgrade, volume deletion, or private telemetry reset is needed. Never
force-push main or move an existing release tag.
