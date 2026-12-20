"""Explicit local CLI. No live calls on import, CI, or mock mode."""
import argparse
import asyncio
import json
from pathlib import Path

from app.analysis.diagnostics import POLICY_VERSION
from app.analysis.schema import validate_grounded
from app.evaluation.corpus import load_corpus, sanitized
from app.evaluation.runner import MAX_CALLS, MODELS, run_evaluation
from app.evaluation.review import grade, template
from app.evaluation.metrics import automatic


def write_new(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def load_report(path):
    report = json.loads(path.read_text(encoding="utf-8"))
    cases, checksum = load_corpus()
    version = report["report_version"]
    if (report["corpus_sha256"] != checksum or report["origin"] != "simulated" or
            version not in ("1.0", "1.1") or
            (version == "1.1" and report.get("analysis_policy") != POLICY_VERSION)):
        raise ValueError("Report provenance or corpus mismatch")
    if report["mode"] not in ("mock", "gemini") or len(report["records"]) != len(cases):
        raise ValueError("Incomplete report")
    for record, case in zip(report["records"], cases):
        labels = {k: v for k, v in case.items() if k != "rows"}
        if any(record.get(k) != v for k, v in labels.items()) or record["evidence"] != sanitized(case["rows"]):
            raise ValueError("Report does not match fixed corpus")
        status, kind, result = record["status"], record["kind"], record["result"]
        slot, attempts = record["provider_call_slot_used"], record["attempts"]
        if (status not in ("not_run", "failed", "completed", "abstained") or
                kind not in ("none", "model", "mock") or type(slot) is not bool or
                type(attempts) is not int or not 0 <= attempts <= int(slot) or
                (status in ("completed", "abstained")) != (result is not None) or
                (result is not None and result["decision"] !=
                 ("analyzed" if status == "completed" else "abstained")) or
                (kind == "model" and (report["mode"] != "gemini" or attempts != 1 or result is None)) or
                (kind == "mock" and (report["mode"] != "mock" or status != "completed")) or
                (report["mode"] == "mock" and slot) or
                (status == "not_run" and slot) or
                (result is not None and kind == "none" and (status != "abstained" or slot))):
            raise ValueError("Inconsistent inference outcome")
        if version == "1.1" and kind in ("model", "mock"):
            validate_grounded(json.dumps(result), record["evidence"])
    slots = sum(r["provider_call_slot_used"] for r in report["records"])
    budget = report["provider_call_budget"]
    if (type(budget) is not int or not 0 <= slots <= budget <= MAX_CALLS or
            slots != report["provider_call_slots_used"] or
            (report["mode"] == "mock" and budget != 0)):
        raise ValueError("Invalid provider budget")
    if automatic(report["records"]) != report["automatic_metrics"]:
        raise ValueError("Report metrics mismatch")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--mode", choices=("mock", "gemini"), default="mock")
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--confirm-free-tier", action="store_true")
    run.add_argument("--max-calls", type=int, default=MAX_CALLS)
    run.add_argument("--model", choices=MODELS, default=MODELS[0])
    review = sub.add_parser("review-template")
    review.add_argument("--report", type=Path, required=True)
    review.add_argument("--output", type=Path, required=True)
    grading = sub.add_parser("grade")
    grading.add_argument("--report", type=Path, required=True)
    grading.add_argument("--review", type=Path, required=True)
    grading.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.output.exists():
            raise ValueError("Output exists; choose a new path")
        if args.command == "run":
            report = asyncio.run(run_evaluation(args.mode, confirm_free_tier=args.confirm_free_tier,
                                                max_calls=args.max_calls, model=args.model))
        elif args.command == "review-template":
            report = template(load_report(args.report))
        else:
            report = grade(load_report(args.report), json.loads(args.review.read_text(encoding="utf-8")))
        write_new(args.output, report)
    except (ValueError, KeyError, TypeError, OSError):
        # Never emit exception bodies which could contain keys or model content.
        parser.exit(2, "Evaluation blocked: check configuration, input report/review, and unused output path.\n")
    if args.command == "run":
        print(json.dumps(report["automatic_metrics"], indent=2))
        if report["automatic_metrics"]["failed"] or report["automatic_metrics"]["not_run"]:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
