"""Orchestration tests do not start Docker or a load generator."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from loadtests import ci_benchmark


class ProgressionTests(unittest.TestCase):
    def test_failure_skips_later_profiles_and_cleans_up(self):
        env = {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted",
               "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": "refs/heads/main",
               "GITHUB_RUN_ID": "123", "GITHUB_RUN_ATTEMPT": "1"}
        for results, expected in (([False], ["smoke"]), ([True, False], ["smoke", "small"]),
                                  ([True, True, True], ["smoke", "small", "medium"])):
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as tmp:
                reports = Path(tmp) / "reports"

                def command(args, **kwargs):
                    output = ""
                    if args[-3:] == ["ps", "-q", "web"]:
                        output = "a" * 64
                    elif args[:3] == ["docker", "network", "inspect"]:
                        output = "true"
                    elif args[:2] == ["docker", "inspect"]:
                        output = "{}"
                    return SimpleNamespace(stdout=output, returncode=0)

                with (patch.dict("os.environ", env, clear=True),
                      patch.object(ci_benchmark, "REPORTS", reports),
                      patch.object(ci_benchmark, "run", side_effect=command) as run,
                      patch.object(ci_benchmark, "profile_run", side_effect=results) as profile,
                      contextlib.redirect_stdout(io.StringIO())):
                    exit_code = ci_benchmark.main()
                self.assertEqual([c.args[-1] for c in profile.call_args_list], expected)
                self.assertEqual(exit_code, int(not all(results)))
                self.assertTrue(any("down" in c.args[0] and "--volumes" in c.args[0]
                                    for c in run.call_args_list))
                report = json.loads((reports / "run.json").read_text())
                self.assertEqual([p for p, s in report["stages"].items() if s != "not_run"], expected)

    def test_non_dispatch_denied_before_any_docker_action(self):
        with patch.dict("os.environ", {}, clear=True), patch.object(ci_benchmark, "run") as run:
            with self.assertRaises(SystemExit):
                ci_benchmark.main()
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
