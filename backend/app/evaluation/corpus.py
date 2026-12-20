"""Fixed synthetic corpus; only strictly allowlisted snapshots reach inference."""
import hashlib
import json
import math
import re
from pathlib import Path

from app.analysis.evidence import METRICS, SIGNALS, snapshot

CORPUS = Path(__file__).with_name("corpus.json")


def sanitized(rows):
    evidence = snapshot(rows)
    if len(evidence) > 20 or len({r["event_id"] for r in evidence}) != len(evidence):
        raise ValueError("Invalid evidence cardinality")
    for r in evidence:
        common = {"event_id", "service", "kind"}
        if type(r["event_id"]) is not int or r["event_id"] <= 0 or not re.fullmatch(r"service-(?:[1-9]|1[0-9]|20)", r["service"]):
            raise ValueError("Invalid evidence identifier")
        def number(value):
            return type(value) in (int, float) and math.isfinite(value)
        if r["kind"] == "log":
            valid = (set(r) == common | {"severity", "signals"} and
                     r["severity"] in ("DEBUG", "INFO", "WARN", "ERROR", "FATAL") and
                     isinstance(r["signals"], list) and set(r["signals"]) <= SIGNALS.keys())
        elif r["kind"] == "trace":
            valid = (set(r) == common | {"status", "duration_ms"} and
                     r["status"] in ("ok", "error") and number(r["duration_ms"]) and
                     0 <= r["duration_ms"] <= 86400000)
        elif r["kind"] == "metric":
            valid = (set(r) == common | {"name", "unit", "value"} and
                     (r["name"], r["unit"]) in METRICS and number(r["value"]) and
                     0 <= r["value"] <= (100 if r["unit"] == "percent" else 86400000))
        else:
            valid = False
        if not valid:
            raise ValueError("Non-allowlisted evaluation evidence")
    return evidence


def load_corpus():
    raw = CORPUS.read_bytes()
    data = json.loads(raw)
    if data["origin"] != "simulated" or data["version"] != "1.0":
        raise ValueError("Unsupported evaluation corpus")
    cases = data["cases"]
    if not 1 <= len(cases) <= 20 or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Invalid corpus size or duplicate case")
    seen = set()
    for c in cases:
        if c["origin"] != "simulated" or c["expected_decision"] not in ("analyzed", "abstained"):
            raise ValueError("Invalid evaluation label")
        if not 1 <= len(c["rows"]) <= 20 or any(not r["source"].startswith("sim-") for r in c["rows"]):
            raise ValueError("Only synthetic fixture rows allowed")
        evidence = sanitized(c["rows"])
        ids = {r["event_id"] for r in evidence}
        if ids & seen or not set(c["support_ids"]) <= ids:
            raise ValueError("Duplicate or invalid rubric evidence ID")
        seen.update(ids)
        if bool(c["expected_hypotheses"]) != (c["expected_decision"] == "analyzed"):
            raise ValueError("Inconsistent hypothesis label")
        if type(c["expected_local_abstention"]) is not bool:
            raise ValueError("Invalid local abstention label")
    return cases, hashlib.sha256(raw).hexdigest()
