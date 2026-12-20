"""Strict output contract; citations must belong to the immutable input snapshot."""
import json
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.analysis.diagnostics import ABSTENTION, UNCERTAINTY, diagnostic_options

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
EvidenceId = Annotated[int, Field(ge=1)]
Ids = Annotated[list[EvidenceId], Field(min_length=1, max_length=20)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Hypothesis(Strict):
    cause: Text
    reasoning: Text
    uncertainty: Literal["high", "medium", "low"]
    evidence_ids: Ids


class Recommendation(Strict):
    action: Text
    rationale: Text
    evidence_ids: Ids


class Analysis(Strict):
    decision: Literal["analyzed", "abstained"]
    uncertainty: Text
    hypotheses: Annotated[list[Hypothesis], Field(max_length=3)]
    recommendations: Annotated[list[Recommendation], Field(max_length=4)]

    @model_validator(mode="after")
    def coherent(self):
        if self.decision == "abstained" and (self.hypotheses or self.recommendations):
            raise ValueError("Abstention cannot include findings")
        if self.decision == "analyzed" and (not self.hypotheses or not self.recommendations):
            raise ValueError("Findings require hypotheses and recommendations")
        return self


# Output is not executed. Reject obvious credentials/PII, control characters and private keys.
SENSITIVE = re.compile(
    r"(?i)(?:\b(?:sk-[a-z0-9_-]{8,}|AIza[a-z0-9_-]{20,}|bearer\s+[a-z0-9._-]{8,}|"
    r"(?:password|secret|api[_ -]?key|token)\s*[:=]\s*\S+)|"
    r"-----BEGIN .*PRIVATE KEY-----|[\w.+-]+@[\w.-]+\.[a-z]{2,}|"
    r"\b(?:\d{1,3}\.){3}\d{1,3}\b|[\x00-\x08\x0b\x0c\x0e-\x1f])"
)


# Conservative defense in depth: catch explicit command snippets and common
# destructive operations. Not a semantic recommendation-safety guarantee.
COMMAND = re.compile(
    r"(?i)(?:```|\b(?:drop|truncate)\s+(?:table|database)\b|"
    r"\brm\s+-[a-z]*[rf][a-z]*\s+|"
    r"\bkubectl\s+(?:delete|exec|apply|scale|patch|drain)\b|"
    r"\b(?:sudo|powershell|cmd\.exe)\s+|"
    r"\b(?:disable|bypass|turn off)\s+(?:all\s+)?(?:authentication|authorization|access controls)\b)"
)


def validate(raw, evidence):
    def unique_object(pairs):
        obj = {}
        for key,value in pairs:
            if key in obj:
                raise ValueError("Duplicate JSON field")
            obj[key] = value
        return obj
    result = Analysis.model_validate(json.loads(raw, object_pairs_hook=unique_object))
    allowed = {row["event_id"] for row in evidence}
    for item in [*result.hypotheses, *result.recommendations]:
        ids = item.evidence_ids
        if len(ids) != len(set(ids)) or not set(ids) <= allowed:
            raise ValueError("Invalid evidence citation")
    if SENSITIVE.search(result.model_dump_json()):
        raise ValueError("Possible sensitive output")
    for text in [result.uncertainty, *(v for h in result.hypotheses for v in (h.cause,h.reasoning)),
                 *(v for r in result.recommendations for v in (r.action,r.rationale))]:
        if COMMAND.search(text):
            raise ValueError("Possible executable or destructive recommendation")
        if any(ord(c) < 32 and c not in "\n\t" for c in text):
            raise ValueError("Control character in output")
    return result.model_dump(mode="json")


def abstain(reason):
    return Analysis(decision="abstained", uncertainty=reason, hypotheses=[], recommendations=[]).model_dump(mode="json")


def validate_grounded(raw, evidence):
    """Enforce new inference policy without changing historical report validation.

    Unrestricted prose cannot be reliably checked for causal hallucinations.
    A model may rank/select only the server-generated diagnostic leads and
    their paired diagnostic recommendations, or abstain without findings.
    """
    result = validate(raw, evidence)
    if result["decision"] == "abstained":
        if result["uncertainty"] != ABSTENTION:
            raise ValueError("Unsupported abstention narrative")
        return result
    if result["uncertainty"] != UNCERTAINTY:
        raise ValueError("Unsupported uncertainty narrative")
    options = diagnostic_options(evidence)

    def canonical(item):
        return {**item, "evidence_ids": sorted(item["evidence_ids"])}

    selected = []
    for hypothesis in result["hypotheses"]:
        match = next((i for i, option in enumerate(options)
                      if canonical(hypothesis) == option["hypothesis"]), None)
        if match is None or match in selected:
            raise ValueError("Unsupported or duplicate diagnostic lead")
        selected.append(match)
    expected = [options[i]["recommendation"] for i in selected]
    actual = [canonical(rec) for rec in result["recommendations"]]
    if len(actual) != len(expected) or any(rec not in actual for rec in expected):
        raise ValueError("Unsupported or missing paired recommendation")
    return result
