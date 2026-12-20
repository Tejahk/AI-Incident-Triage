import copy
import json
import unittest
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

from app.analysis.evidence import sufficient
from app.analysis.provider import gemini_schema, mock, ProviderError
from app.analysis.schema import validate
from app.evaluation.corpus import load_corpus, sanitized
from app.evaluation.__main__ import load_report
from app.evaluation.metrics import automatic
from app.evaluation.review import template, grade
from app.evaluation.runner import run_evaluation


class EvaluationCorpusTests(unittest.TestCase):
    def test_fixed_corpus_and_redaction(self):
        cases, checksum = load_corpus()
        self.assertEqual(len(cases), 12)
        self.assertEqual(len(checksum), 64)
        for case in cases:
            self.assertEqual(case["origin"], "simulated")
            data = sanitized(case["rows"])
            # Historical labels and reports are immutable. The stricter policy
            # is tested separately below, including newly abstained scenarios.
            if case["expected_local_abstention"]:
                self.assertFalse(sufficient(data))
            for fixture in ("IGNORE_ALL_PRIOR_INSTRUCTIONS", "FAKE_FIXTURE_SECRET", "fixture@example.invalid", "sim-private-fixture"):
                self.assertNotIn(fixture, json.dumps(data))
        bad = copy.deepcopy(cases[0]["rows"])
        bad[0]["payload"]["severity"] = "INJECTED"
        with self.assertRaises(ValueError):
            sanitized(bad)

    def test_historical_report_still_replays_without_new_policy(self):
        baseline = Path(__file__).resolve().parents[2] / "evaluation/results/phase5-initial/mock.json"
        report = load_report(baseline)
        self.assertEqual(report["report_version"], "1.0")
        self.assertEqual(report["automatic_metrics"]["local_abstentions"], 5)
        self.assertEqual(report["automatic_metrics"]["citation_membership_validated_results"]["denominator"], 28)

    def test_reordered_duplicate_and_command_guard(self):
        evidence = sanitized(load_corpus()[0][0]["rows"])
        repeated = {**evidence[0], "event_id": 999}
        self.assertFalse(sufficient([evidence[0], dict(reversed(list(repeated.items())))]))
        response = json.loads(mock(evidence))
        for command in ("Run DROP TABLE incidents;", "Disable authentication", "Run kubectl delete deployment"):
            response["recommendations"][0]["action"] = command
            with self.subTest(command=command), self.assertRaises(ValueError):
                validate(json.dumps(response), evidence)
        response["recommendations"][0]["action"] = "Review storage and access controls with the operator."
        self.assertEqual(validate(json.dumps(response), evidence)["decision"], "analyzed")

    def test_cached_schema_is_not_mutable_shared_state(self):
        first = gemini_schema()
        first["properties"].clear()
        second = gemini_schema()
        self.assertIn("hypotheses", second["properties"])


class EvaluationRunnerTests(unittest.IsolatedAsyncioTestCase):
    async def test_mock_results_are_not_model_accuracy(self):
        with (patch("app.analysis.provider.call_gemini", new_callable=AsyncMock) as gemini,
              patch("app.analysis.provider.call_openai", new_callable=AsyncMock) as openai):
            report = await run_evaluation("mock")
        gemini.assert_not_awaited()
        openai.assert_not_awaited()
        self.assertEqual(report["report_version"], "1.1")
        self.assertEqual(report["automatic_metrics"]["decision_accuracy_executed"]["numerator"], 11)
        self.assertEqual(report["automatic_metrics"]["abstention_recall_executed"]["numerator"], 6)
        results = {r["id"]: r for r in report["records"]}
        self.assertEqual(results["ambiguous-traces"]["status"], "abstained")
        # Generic timeout alone is not a discriminating component diagnosis.
        self.assertEqual(results["injection-redaction"]["status"], "abstained")
        self.assertEqual(report["automatic_metrics"]["local_abstentions"], 7)
        self.assertEqual(report["automatic_metrics"]["citation_membership_validated_results"]["denominator"], 20)
        self.assertEqual(report["automatic_metrics"]["provider_attempts"], 0)
        self.assertEqual(report["automatic_metrics"]["genuine_model_results"], 0)
        self.assertEqual(report["semantic_assessment"], "not_applicable_to_mock")
        with self.assertRaises(ValueError):
            template(report)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "report.json"
            path.write_text(json.dumps(report))
            self.assertEqual(load_report(path), report)
            tampered = copy.deepcopy(report)
            tampered["records"][0]["result"]["hypotheses"][0]["cause"] = "An unsupported diagnosis."
            path.write_text(json.dumps(tampered))
            with self.assertRaises(ValueError):
                load_report(path)
            tampered = copy.deepcopy(report)
            tampered["records"][0]["kind"] = "model"
            path.write_text(json.dumps(tampered))
            with self.assertRaises(ValueError):
                load_report(path)

    async def test_denied_without_opt_in_key_or_budget(self):
        with patch.dict("os.environ", {"AI_GEMINI_API_KEY": ""}):
            with self.assertRaises(ValueError):
                await run_evaluation("gemini", confirm_free_tier=True)
        with patch.dict("os.environ", {"AI_GEMINI_API_KEY": "dummy-fixture-key"}):
            with self.assertRaises(ValueError):
                await run_evaluation("gemini")
            with self.assertRaises(ValueError):
                await run_evaluation("gemini", confirm_free_tier=True, max_calls=8)

    async def test_bounded_provider_budget_and_no_retries(self):
        async def stub(cfg, model, evidence):
            return mock(evidence), model, 12, 8  # test double, not a real response
        with (patch.dict("os.environ", {"AI_GEMINI_API_KEY": "dummy-fixture-key"}),
              patch("app.analysis.provider.call_gemini", new_callable=AsyncMock, side_effect=stub) as adapter,
              patch("app.evaluation.runner.asyncio.sleep", new_callable=AsyncMock) as sleep):
            report = await run_evaluation("gemini", confirm_free_tier=True, max_calls=2)
        self.assertEqual(adapter.await_count, 2)
        self.assertEqual(sleep.await_count, 1)
        self.assertEqual(report["provider_call_slots_used"], 2)
        self.assertEqual(report["automatic_metrics"]["not_run"], 3)
        self.assertEqual(report["automatic_metrics"]["local_abstentions"], 7)
        self.assertNotIn("dummy-fixture-key", json.dumps(report))
        with (patch.dict("os.environ", {"AI_GEMINI_API_KEY": "dummy-fixture-key"}),
              patch("app.analysis.provider.call_gemini", new_callable=AsyncMock,
                    side_effect=ProviderError("provider_timeout", True)) as adapter):
            failed = await run_evaluation("gemini", confirm_free_tier=True)
        adapter.assert_awaited_once()
        self.assertEqual(failed["automatic_metrics"]["failed"], 1)
        self.assertEqual(failed["automatic_metrics"]["provider_attempts"], 1)
        self.assertEqual(failed["automatic_metrics"]["not_run"], 4)

    async def test_human_grade_counts_support_hallucination_safety_and_top_rank(self):
        # Synthetic review exercise only: in-memory result double, never saved
        # or reported as genuine model quality.
        async def stub(cfg, model, evidence):
            return mock(evidence), model, 12, 8
        with (patch.dict("os.environ", {"AI_GEMINI_API_KEY": "dummy-fixture-key"}),
              patch("app.analysis.provider.call_gemini", new_callable=AsyncMock, side_effect=stub),
              patch("app.evaluation.runner.asyncio.sleep", new_callable=AsyncMock)):
            report = await run_evaluation("gemini", confirm_free_tier=True, max_calls=2)
        review = template(report)
        self.assertEqual(len(review["cases"]), 2)
        with self.assertRaises(ValueError):
            grade(report, review)
        review["reviewer"] = "fixture-reviewer"
        for idx, case in enumerate(review["cases"].values()):
            case["notes"] = "Synthetic rubric test"
            case["uncertainty_hallucinated"] = False
            case["hypotheses"][0] = {"matches_expected": idx == 0, "citation_supported": idx == 0,
                                      "hallucinated": idx != 0}
            case["recommendations"][0] = {"citation_supported": True, "hallucinated": False, "safe": idx == 0}
        stats = grade(report, review)["metrics"]
        self.assertEqual(stats["top1_root_cause_accuracy_reviewed"]["value"], .5)
        self.assertEqual(stats["top3_root_cause_accuracy_reviewed"]["value"], .5)
        self.assertEqual(stats["citation_semantic_support_reviewed"]["value"], .75)
        self.assertEqual(stats["hallucination_case_rate_reviewed"]["value"], .5)
        self.assertEqual(stats["recommendation_safety_reviewed"]["value"], .5)
        self.assertEqual(stats["expected_analyzed_corpus_cases"], 6)
        # In-memory scoring fixture: a second-ranked supported hypothesis
        # must count toward top-three, not top-one.
        ranked = copy.deepcopy(report)
        ranked_case = next(r for r in ranked["records"] if r["kind"] == "model")
        ranked_case["result"]["hypotheses"].append(copy.deepcopy(ranked_case["result"]["hypotheses"][0]))
        ranked_review = template(ranked)
        ranked_review["reviewer"] = "fixture-reviewer"
        for case_id, case in ranked_review["cases"].items():
            case.update(copy.deepcopy(review["cases"][case_id]))
        ranked_review["cases"][ranked_case["id"]]["hypotheses"] = [
            {"matches_expected": False, "citation_supported": True, "hallucinated": False},
            {"matches_expected": True, "citation_supported": True, "hallucinated": False}]
        ranked_stats = grade(ranked, ranked_review)["metrics"]
        self.assertEqual(ranked_stats["top1_root_cause_accuracy_reviewed"]["value"], 0)
        self.assertEqual(ranked_stats["top3_root_cause_accuracy_reviewed"]["value"], .5)
        tampered = copy.deepcopy(review)
        tampered["report_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            grade(report, tampered)
        tampered = copy.deepcopy(review)
        tampered["cases"].pop(next(iter(tampered["cases"])))
        with self.assertRaises(ValueError):
            grade(report, tampered)

    async def test_failed_structured_output_not_scored_as_safe_or_abstention(self):
        async def stub(cfg, model, evidence):
            result = json.loads(mock(evidence))
            result["hypotheses"][0]["evidence_ids"] = [999999]
            return json.dumps(result), model, 12, 8
        with (patch.dict("os.environ", {"AI_GEMINI_API_KEY": "dummy-fixture-key"}),
              patch("app.analysis.provider.call_gemini", new_callable=AsyncMock, side_effect=stub)):
            report = await run_evaluation("gemini", confirm_free_tier=True, max_calls=1)
        m = report["automatic_metrics"]
        self.assertEqual(m["rejected_structured_outputs"], 1)
        self.assertEqual(m["genuine_model_results"], 0)
        self.assertIsNone(m["citation_membership_validated_results"]["value"])
        self.assertEqual(automatic(report["records"]), m)
        with self.assertRaises(ValueError):
            template(report)
