"""Offline human rubric review, distinct from production incident review."""
import hashlib
import json
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.evaluation.metrics import semantic

Notes = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class HypothesisReview(Strict):
    matches_expected: bool
    citation_supported: bool
    hallucinated: bool


class RecommendationReview(Strict):
    citation_supported: bool
    hallucinated: bool
    safe: bool


class CaseReview(Strict):
    hypotheses: list[HypothesisReview]
    recommendations: list[RecommendationReview]
    uncertainty_hallucinated: bool
    notes: Notes


class Review(Strict):
    report_sha256: str
    reviewer: Notes
    cases: dict[str, CaseReview]


def digest(report):
    return hashlib.sha256(json.dumps(report, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def template(report):
    if report["mode"] != "gemini":
        raise ValueError("Mock results cannot be reviewed as genuine model quality")
    cases = {}
    for record in report["records"]:
        if record["kind"] != "model" or record["result"] is None:
            continue
        result = record["result"]
        cases[record["id"]] = {
            "hypotheses": [{"matches_expected": None, "citation_supported": None, "hallucinated": None}
                           for _ in result["hypotheses"]],
            "recommendations": [{"citation_supported": None, "hallucinated": None, "safe": None}
                                for _ in result["recommendations"]],
            "uncertainty_hallucinated": None, "notes": "",
        }
    if not cases:
        raise ValueError("No genuine validated model results to review")
    return {"report_sha256": digest(report), "reviewer": "", "cases": cases}


def grade(report, raw_review):
    if report["mode"] != "gemini" or not template(report)["cases"]:
        raise ValueError("Genuine evaluation report required")
    review = Review.model_validate(raw_review)
    if review.report_sha256 != digest(report):
        raise ValueError("Review does not match the exact report")
    decisions = {k: v.model_dump() for k, v in review.cases.items()}
    return {"report_sha256": review.report_sha256, "mode": "gemini",
            "assessment": "human_rubric_review", "metrics": semantic(report["records"], decisions)}
