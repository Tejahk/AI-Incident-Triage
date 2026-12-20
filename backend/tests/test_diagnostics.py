"""Regression cases independent of the labeled evaluation corpus."""
import copy
import json
import unittest
from unittest.mock import AsyncMock, patch

from app.analysis.diagnostics import ABSTENTION, UNCERTAINTY, diagnostic_options
from app.analysis.evidence import sufficient
from app.analysis.provider import analyze, mock
from app.analysis.schema import abstain, validate_grounded
from app.core.config import Settings


def log(event_id, *signals, service="service-1", severity="ERROR"):
    return dict(event_id=event_id, kind="log", service=service, severity=severity, signals=list(signals))


def trace(event_id, duration=1500, service="service-1", status="error"):
    return dict(event_id=event_id, kind="trace", service=service, duration_ms=duration, status=status)


def metric(event_id, name, value, unit, service="service-1"):
    return dict(event_id=event_id, kind="metric", service=service, name=name, value=value, unit=unit)


AMBIGUOUS = (
    [trace(19), trace(3, 2200, "service-4")],
    [trace(33, 2000, status="ok"), metric(9, "http.probe.duration", 3500, "ms")],
    [log(81, "timeout"), trace(25)],
    [log(1, "database"), trace(8)],
    [log(18, "memory_pressure"), trace(22, 5, status="ok")],
    [log(11, "authentication_failure"), log(12, "disk_pressure")],
    [log(10, "disk_pressure"), log(12, "disk_pressure", severity="FATAL")],
    [metric(90, "disk.used", 96, "percent"), metric(41, "disk.used", 99, "percent")],
    [log(4, "memory_pressure", severity="INFO"), trace(99)],
    [log(1, "memory_pressure"), trace(5, service="service-3")],
    [log(3, "connection_refused", "database"), log(12, "database", "connection_refused")],
)
ACTIONABLE = [
    log(44, "memory_pressure"), trace(2),
    log(23, "disk_pressure", service="service-2"),
    metric(98, "disk.used", 95, "percent", service="service-2"),
]


class DiagnosticTests(unittest.TestCase):
    def test_unseen_ambiguous_scenarios_abstain(self):
        for evidence in AMBIGUOUS:
            with self.subTest(evidence=evidence):
                self.assertFalse(sufficient(evidence))
                self.assertEqual(diagnostic_options(evidence), [])
                self.assertFalse(sufficient(list(reversed(evidence))))

    def test_specific_indicator_and_corroboration_produce_only_broad_leads(self):
        options = diagnostic_options(ACTIONABLE)
        self.assertEqual(len(options), 2)
        self.assertEqual(options, diagnostic_options(list(reversed(ACTIONABLE))))
        self.assertEqual({tuple(x["hypothesis"]["evidence_ids"]) for x in options}, {(2, 44), (23, 98)})
        self.assertTrue(all(x["hypothesis"]["uncertainty"] == "high" for x in options))
        # Distinct service aliases may report a common diagnostic family;
        # they do not establish dependency links or a causal sequence.
        self.assertTrue(sufficient([log(17, "authentication_failure"),
                                    log(39, "authentication_failure", service="service-4")]))
        self.assertTrue(sufficient([log(49, "connection_refused"), trace(9)]))

    def test_model_can_rank_or_abstain_but_cannot_invent_findings(self):
        options = diagnostic_options(ACTIONABLE)
        ranked = list(reversed(options))
        result = {"decision": "analyzed", "uncertainty": UNCERTAINTY,
                  "hypotheses": [o["hypothesis"] for o in ranked],
                  "recommendations": [o["recommendation"] for o in ranked]}
        self.assertEqual(validate_grounded(json.dumps(result), ACTIONABLE), result)
        self.assertEqual(validate_grounded(json.dumps(abstain(ABSTENTION)), ACTIONABLE)["decision"], "abstained")
        mutations = [
            ("hypotheses", "cause", "The memory leak in a cache caused an outage."),
            ("hypotheses", "reasoning", "The first error caused a downstream failure."),
            ("hypotheses", "reasoning", "Event 44 occurred before event 2."),
            ("hypotheses", "reasoning", "Possibly a specific kernel allocator fault."),
            ("hypotheses", "uncertainty", "low"),
            ("hypotheses", "evidence_ids", [2, 23]),
            ("hypotheses", "evidence_ids", [44]),
            ("recommendations", "action", "Restart the memory allocator now."),
            ("recommendations", "rationale", "The database outage caused this issue."),
            ("recommendations", "evidence_ids", [2, 23]),
        ]
        for section, field, value in mutations:
            modified = copy.deepcopy(result)
            modified[section][0][field] = value
            with self.subTest(section=section, field=field, value=value), self.assertRaises(ValueError):
                validate_grounded(json.dumps(modified), ACTIONABLE)
        for change in (
            {**result, "uncertainty": "Disk exhaustion definitely caused the outage."},
            {**result, "hypotheses": [result["hypotheses"][0]] * 2},
            {**result, "recommendations": result["recommendations"][:1]},
            abstain("A deployment caused the incident."),
        ):
            with self.assertRaises(ValueError):
                validate_grounded(json.dumps(change), ACTIONABLE)
        with self.assertRaises(ValueError):
            validate_grounded(json.dumps(result), AMBIGUOUS[0])


class DiagnosticProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_ambiguous_evidence_never_invokes_any_provider(self):
        with (patch("app.analysis.provider.call_gemini", new_callable=AsyncMock) as gemini,
              patch("app.analysis.provider.call_openai", new_callable=AsyncMock) as openai):
            for mode in ("mock", "openai", "gemini"):
                cfg = Settings(ai_provider=mode)
                for evidence in AMBIGUOUS:
                    outcome = await analyze(cfg, mode, cfg.analysis_model(), evidence, "simulated")
                    self.assertEqual((outcome.status, outcome.kind, outcome.attempts), ("abstained", "none", 0))
                    self.assertEqual(outcome.result["hypotheses"], [])
                    self.assertEqual(outcome.result["recommendations"], [])
            gemini.assert_not_awaited()
            openai.assert_not_awaited()

    async def test_unsupported_provider_output_fails_closed_with_usage_preserved(self):
        for mode in ("openai", "gemini"):
            cfg = Settings(ai_provider=mode)
            with patch(f"app.analysis.provider.call_{mode}", new_callable=AsyncMock) as adapter:
                invented = json.loads(mock(ACTIONABLE))
                invented["hypotheses"][0]["reasoning"] = "A traffic spike caused the incident."
                adapter.return_value = (json.dumps(invented), "test-model", 123, 45)
                result = await analyze(cfg, mode, cfg.analysis_model(), ACTIONABLE, "simulated")
                self.assertEqual((result.status, result.error, result.result), ("failed", "invalid_structured_output", None))
                self.assertEqual((result.attempts, result.input_tokens, result.output_tokens), (1, 123, 45))
                adapter.assert_awaited_once()

    async def test_origin_and_disabled_checks_precede_abstention(self):
        for mode in ("gemini", "openai", "disabled"):
            cfg = Settings(ai_provider=mode, ai_allow_real=False)
            outcome = await analyze(cfg, mode, cfg.analysis_model(), AMBIGUOUS[0], "real")
            self.assertEqual((outcome.status, outcome.error), ("failed", "provider_disabled_or_origin_denied"))
