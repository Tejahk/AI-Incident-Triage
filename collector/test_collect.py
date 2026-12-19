import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from collector.collect import collect, deliver, validate_url


class Handler(BaseHTTPRequestHandler):
    attempts = []

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.attempts.append(body)
        self.send_response(503 if len(self.attempts) == 1 else 200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"origin": "real", "inserted": 4, "duplicates": 0}).encode())


class CollectorTests(unittest.TestCase):
    def test_real_probe_disk_and_stable_retry(self):
        Handler.attempts = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            batch = collect(url, "test-host", ".")
            self.assertEqual(len(batch["events"]), 4)
            self.assertEqual(batch["events"][0]["message"], "HTTP probe returned 200")
            self.assertEqual(batch["events"][3]["status"], "ok")
            self.assertGreaterEqual(batch["events"][1]["value"], 0)
            with patch("collector.collect.time.sleep"):
                self.assertEqual(deliver(url, "r" * 40, batch)["inserted"], 4)
            self.assertEqual(Handler.attempts[0], Handler.attempts[1])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_reject_insecure_remote_and_embedded_credentials(self):
        for url in ("http://example.org", "https://user:secret@example.org", "file:///tmp/test"):
            with self.assertRaises(ValueError):
                validate_url(url)
