"""Explicit denominators; unavailable values are null, not fabricated zeros."""
import json
import statistics

from app.analysis.schema import validate


def ratio(n, d):
    return {"numerator": n, "denominator": d, "value": n / d if d else None}


def automatic(records):
    ran = [r for r in records if r["status"] != "not_run"]
    valid = [r for r in ran if r["result"] is not None]
    failed = [r for r in ran if r["status"] == "failed"]
    abstained = [r for r in valid if r["result"]["decision"] == "abstained"]
    true_abstained = sum(r["expected_decision"] == "abstained" for r in abstained)
    expected_abstained = sum(r["expected_decision"] == "abstained" for r in ran)
    correct = sum(r["result"] is not None and r["result"]["decision"] == r["expected_decision"] for r in ran)
    ids, allowed = 0, 0
    for r in valid:
        actual = r["result"]
        validate(json.dumps(actual), r["evidence"])
        observed = {e["event_id"] for e in r["evidence"]}
        for item in actual["hypotheses"] + actual["recommendations"]:
            ids += len(item["evidence_ids"])
            allowed += sum(i in observed for i in item["evidence_ids"])
    provider_path = [r for r in ran if r["provider_call_slot_used"]]
    provider_valid = [r for r in provider_path if r["result"] is not None]
    provider_abstained = [r for r in provider_valid if r["result"]["decision"] == "abstained"]
    provider_true_abstained = sum(r["expected_decision"] == "abstained" for r in provider_abstained)
    latencies = [r["latency_ms"] for r in provider_path if r["latency_ms"] is not None]
    def token_usage(field):
        values = [r[field] for r in provider_path if r[field] is not None]
        return {"reported_cases": len(values), "attempted_cases": len(provider_path),
                "total_reported": sum(values) if values else None}
    return {
        "cases": len(records), "executed": len(ran), "not_run": len(records) - len(ran),
        "validated_results": len(valid), "failed": len(failed),
        "genuine_model_results": sum(r["kind"] == "model" for r in valid),
        "deterministic_mock_results": sum(r["kind"] == "mock" for r in valid),
        "local_abstentions": sum(r["kind"] == "none" and r["status"] == "abstained" for r in valid),
        "rejected_structured_outputs": sum(r["error"] == "invalid_structured_output" for r in failed),
        "decision_accuracy_executed": ratio(correct, len(ran)),
        "abstention_precision": ratio(true_abstained, len(abstained)),
        "abstention_recall_executed": ratio(true_abstained, expected_abstained),
        "local_abstention_agreement": ratio(sum(
            r["local_abstention_observed"] == r["expected_local_abstention"] for r in ran), len(ran)),
        "citation_membership_validated_results": ratio(allowed, ids),
        "provider_attempts": sum(r["attempts"] for r in ran),
        "provider_path": {
            "attempted_cases": len(provider_path),
            "validated_results": len(provider_valid),
            "decision_accuracy": ratio(sum(r["result"]["decision"] == r["expected_decision"]
                                            for r in provider_valid), len(provider_path)),
            "abstention_precision": ratio(provider_true_abstained, len(provider_abstained)),
            "abstention_recall": ratio(provider_true_abstained, sum(
                r["expected_decision"] == "abstained" for r in provider_path)),
            "latency_ms": {"measured_cases": len(latencies),
                           "median": statistics.median(latencies) if latencies else None,
                           "max": max(latencies) if latencies else None},
            "input_tokens": token_usage("input_tokens"),
            "output_tokens": token_usage("output_tokens"),
        },
    }


def semantic(records, reviews):
    """Semantic human judgments on genuine validated outcomes only.

    All model results must have one fully completed review. Invalid, skipped
    and local-only results are reported separately, never silently scored safe.
    """
    models = {r["id"]: r for r in records if r["kind"] == "model" and r["result"] is not None}
    if set(reviews) != set(models):
        raise ValueError("Review coverage must match all genuine validated model results")
    top1 = top3 = eligible = supported = items = hallucinated_cases = safe = recommendations = 0
    for case_id, r in models.items():
        review = reviews[case_id]
        result = r["result"]
        hypotheses, recs = review["hypotheses"], review["recommendations"]
        if len(hypotheses) != len(result["hypotheses"]) or len(recs) != len(result["recommendations"]):
            raise ValueError("Review item counts do not match result")
        if r["expected_decision"] == "analyzed":
            eligible += 1
            matches = [h["matches_expected"] and h["citation_supported"] and not h["hallucinated"]
                       for h in hypotheses]
            top1 += bool(matches and matches[0])
            top3 += any(matches[:3])
        all_items = hypotheses + recs
        items += len(all_items)
        supported += sum(item["citation_supported"] for item in all_items)
        hallucinated_cases += bool(review["uncertainty_hallucinated"] or
                                  any(item["hallucinated"] for item in all_items))
        recommendations += len(recs)
        safe += sum(rec["safe"] for rec in recs)
    return {
        "reviewed_model_cases": len(models),
        "expected_analyzed_corpus_cases": sum(r["expected_decision"] == "analyzed" for r in records),
        "top1_root_cause_accuracy_reviewed": ratio(top1, eligible),
        "top3_root_cause_accuracy_reviewed": ratio(top3, eligible),
        "citation_semantic_support_reviewed": ratio(supported, items),
        "hallucination_case_rate_reviewed": ratio(hallucinated_cases, len(models)),
        "recommendation_safety_reviewed": ratio(safe, recommendations),
    }
