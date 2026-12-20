"""Small CPU-only microbenchmark; no model requests or service load."""
import json
import statistics
import time

from app.analysis.provider import gemini_schema, _gemini_schema_json


def main():
    samples = {"uncached": [], "cached": []}
    def uncached():
        return json.loads(_gemini_schema_json.__wrapped__())
    assert uncached() == gemini_schema()
    for _ in range(5):
        uncached()
        gemini_schema()
    for _ in range(200):
        for label, function in (("uncached", uncached), ("cached", gemini_schema)):
            start = time.perf_counter_ns()
            function()
            samples[label].append((time.perf_counter_ns() - start) / 1000)
    print(json.dumps({"iterations_per_path": 200, "unit": "microseconds",
                      "scope": "local schema construction and parsing only",
                      "results": {label: {"median": statistics.median(values), "total": sum(values)}
                                  for label, values in samples.items()}}, indent=2))


if __name__ == "__main__":
    main()
