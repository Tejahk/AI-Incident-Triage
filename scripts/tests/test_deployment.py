from pathlib import Path
import os
import stat
import tempfile
import unittest

from scripts.create_private_env import create
from scripts.smoke_workflow import credentials


class PrivateEnvironmentTests(unittest.TestCase):
    def test_private_defaults_unique_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env.private"
            create(path)
            content = path.read_text()
            values = dict(line.split("=", 1) for line in content.splitlines())
            self.assertEqual(values["AI_PROVIDER"], "mock")
            self.assertEqual(values["AI_ALLOW_REAL"], "false")
            self.assertEqual(values["TELEMETRY_REAL_TOKEN"], "")
            self.assertEqual(values["OPS_REAL_TOKEN"], "")
            self.assertFalse(values["AI_API_KEY"] or values["AI_GEMINI_API_KEY"])
            secrets = [values[k] for k in ("POSTGRES_PASSWORD", "TELEMETRY_SIMULATED_TOKEN", "OPS_SIMULATED_TOKEN")]
            self.assertEqual(len(set(secrets)), 3)
            self.assertTrue(all(len(v) == 64 for v in secrets))
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            with self.assertRaises(FileExistsError):
                create(path)
            self.assertEqual(path.read_text(), content)
            with self.assertRaises(RuntimeError):
                credentials(path)  # explicit smoke scope is required

    def test_smoke_only_accepts_disposable_mock_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env.smoke"
            create(path, smoke=True)
            values = credentials(path)
            self.assertEqual(len(set(values)), 3)
            original = path.read_text()
            for changed in (original.replace("AI_PROVIDER=mock", "AI_PROVIDER=gemini"),
                            original.replace("AI_ALLOW_REAL=false", "AI_ALLOW_REAL=true"),
                            original.replace("AI_GEMINI_API_KEY=", "AI_GEMINI_API_KEY=test-only"),
                            original.replace("TELEMETRY_REAL_TOKEN=", "TELEMETRY_REAL_TOKEN=test-only")):
                path.write_text(changed)
                with self.assertRaises(RuntimeError):
                    credentials(path)
