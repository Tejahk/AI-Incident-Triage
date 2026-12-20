"""Export public, sanitized archived evaluation and benchmark records for the UI."""
import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--check", action="store_true")
args = parser.parse_args()
ROOT = Path(__file__).resolve().parents[1]
reports = {}
for phase, directory in (("before", "phase5-initial"), ("after", "phase5-diagnostic-hardening")):
    report = json.loads((ROOT / "evaluation/results" / directory / "mock.json").read_text())
    reports[phase] = {
        "metrics": report["automatic_metrics"],
        "cases": [{k: row[k] for k in ("id", "scenario", "expected_decision", "expected_hypotheses", "evidence", "kind", "result")}
                  for row in report["records"]]
    }
benchmarks = []
for profile in ("smoke", "small", "medium"):
    gate = json.loads((ROOT / "loadtests/results/ci-50651006908" / profile / "gate.json").read_text())
    benchmarks.append({k: gate[k] for k in ("profile", "scheduled", "sent", "acknowledged", "materialized", "acceptance", "requests_per_second", "p95_ms", "dropped_iterations", "accepted_event_loss", "sql_counts")})
out = ROOT / "frontend/src/data/results.json"
expected = json.dumps({"mock": reports, "benchmarks": benchmarks}, indent=2) + "\n"
scenarios = ROOT / "frontend/src/data/scenarios.json"
registry = (ROOT / "backend/app/simulation/scenarios.json").read_text()
if args.check:
    if out.read_text() != expected or scenarios.read_text() != registry:
        raise SystemExit("Portfolio assets differ from archived reports or server scenarios")
    print("Portfolio assets match source records")
else:
    out.write_text(expected)
    scenarios.write_text(registry)
