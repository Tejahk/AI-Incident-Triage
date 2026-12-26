import tempfile
import unittest
from pathlib import Path

from scripts.verify_demo_artifact import LIVE_ORIGIN, verify


class DemoArtifactTests(unittest.TestCase):
    def test_explicit_policy_and_compiled_origin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / 'index.html'
            script = root / 'bundle.js'
            for mode, origin in (('offline', "'none'"), ('live-gemini', LIVE_ORIGIN)):
                policy = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
                          f"img-src 'self' data:; connect-src {origin}; base-uri 'none'; form-action 'none'; object-src 'none'")
                index.write_text(f'<meta http-equiv="Content-Security-Policy" content="{policy}">')
                script.write_text('const endpoint="' + (LIVE_ORIGIN if mode == 'live-gemini' else '') + '"')
                verify(root, mode)
                with self.assertRaises(ValueError):
                    verify(root, 'offline' if mode == 'live-gemini' else 'live-gemini')
                index.write_text(f'<meta http-equiv="Content-Security-Policy" content="{policy}; connect-src *">')
                with self.assertRaises(ValueError):
                    verify(root, mode)
                index.write_text(f'<meta http-equiv="Content-Security-Policy" content="{policy}">')
                script.write_text('const endpoint="' + ('' if mode == 'live-gemini' else LIVE_ORIGIN) + '"')
                with self.assertRaises(ValueError):
                    verify(root, mode)
