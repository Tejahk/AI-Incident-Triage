"""Reproducible, sequential and bounded evaluation without touching the database."""
import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
import os
import time

from app.analysis.diagnostics import POLICY_VERSION
from app.analysis.evidence import sufficient
from app.analysis.provider import analyze, Outcome
from app.core.config import Settings
from app.evaluation.corpus import load_corpus, sanitized
from app.evaluation.metrics import automatic

MAX_CALLS = 7
MIN_INTERVAL_SECONDS = 12
MODELS = ("gemini-3.5-flash-lite", "gemini-2.5-flash-lite")


async def run_evaluation(mode, *, confirm_free_tier=False, max_calls=MAX_CALLS,
                         model=MODELS[0]):
    if mode not in ("mock", "gemini") or type(max_calls) is not int or not 1 <= max_calls <= MAX_CALLS:
        raise ValueError("Invalid evaluation mode or request budget")
    if model not in MODELS:
        raise ValueError("Model is not allowlisted")
    key = os.environ.get("AI_GEMINI_API_KEY", "") if mode == "gemini" else ""
    if mode == "gemini" and (not confirm_free_tier or not key.strip()):
        raise ValueError("Gemini requires billing-disabled free-tier confirmation and a private environment key")
    cfg = Settings(_env_file=None, ai_provider=mode, ai_gemini_model=model,
                   ai_api_key="", ai_gemini_api_key=key, ai_allow_real=False,
                   ai_timeout_seconds=15)
    cases, corpus_hash = load_corpus()
    records = []
    attempts = 0
    last_start = None
    stop = None
    for case in cases:
        evidence = sanitized(case["rows"])
        needs_provider = sufficient(evidence)
        fields = {k: v for k, v in case.items() if k != "rows"}
        fields["evidence"] = evidence
        fields["provider_call_slot_used"] = False
        if mode == "gemini" and needs_provider and (stop or attempts >= max_calls):
            records.append({**fields, **asdict(Outcome("not_run", error=stop or "request_budget_exhausted")),
                            "local_abstention_observed": None})
            continue
        if mode == "gemini" and needs_provider:
            if last_start is not None:
                delay = MIN_INTERVAL_SECONDS - (time.monotonic() - last_start)
                if delay > 0:
                    await asyncio.sleep(delay)
            last_start = time.monotonic()
            # Count before invocation so even a failed/ambiguous call spends budget.
            attempts += 1
            fields["provider_call_slot_used"] = True
        try:
            outcome = await analyze(cfg, mode, cfg.analysis_model(), evidence,
                                    "simulated", max_attempts=1)
        except Exception:
            outcome = Outcome("failed", error="evaluation_internal_error")
        if mode == "gemini" and needs_provider and outcome.status == "failed" and outcome.error != "invalid_structured_output":
            stop = "provider_stopped_after_failure"
        records.append({**fields, **asdict(outcome), "local_abstention_observed":
                        outcome.status == "abstained" and outcome.kind == "none"})
    summary = automatic(records)
    assessment = "not_applicable_to_mock" if mode == "mock" else (
        "pending_human_review" if summary["genuine_model_results"] else "no_validated_model_results")
    return {
        "report_version": "1.1", "analysis_policy": POLICY_VERSION, "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode, "origin": "simulated", "corpus_sha256": corpus_hash,
        "requested_model": cfg.analysis_model(),
        "provider_call_budget": max_calls if mode == "gemini" else 0,
        "provider_call_slots_used": attempts,
        "provider_min_interval_seconds": MIN_INTERVAL_SECONDS if mode == "gemini" else None,
        "semantic_assessment": assessment,
        "automatic_metrics": summary,
        "records": records,
    }
