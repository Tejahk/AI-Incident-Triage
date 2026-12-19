"""Collect real HTTP probe observations and local disk metrics; no simulated events."""
import argparse
import json
import os
import re
import secrets
import shutil
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from uuid import uuid4


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validate_url(url):
    parsed = urllib.parse.urlsplit(url)
    if not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("Use a URL without credentials or fragments")
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    ):
        raise ValueError("HTTPS required except on loopback")
    return url


def opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def collect(probe_url: str, source: str, disk_path: str) -> dict:
    start = datetime.now(timezone.utc).isoformat()
    clock = time.perf_counter()
    status = None
    try:
        with opener().open(validate_url(probe_url), timeout=5) as response:
            status = response.status
    except urllib.error.HTTPError as exc:
        status = exc.code
        exc.close()
    except (OSError, urllib.error.URLError):
        pass
    duration = (time.perf_counter() - clock) * 1000
    ok = status is not None and 200 <= status < 300
    disk = shutil.disk_usage(disk_path)

    def event(kind, **fields):
        return {"kind": kind, "event_id": str(uuid4()), "source": source,
                "timestamp": start, **fields}

    return {"events": [
        event("log", severity="INFO" if ok else "ERROR",
              message=f"HTTP probe returned {status}" if status is not None else "HTTP probe unavailable"),
        event("metric", name="disk.used", unit="percent", value=disk.used / disk.total * 100),
        event("metric", name="http.probe.duration", unit="ms", value=duration),
        event("trace", trace_id=uuid4().hex, span_id=secrets.token_hex(8),
              operation="http.probe", duration_ms=duration, status="ok" if ok else "error"),
    ]}


def deliver(endpoint, token, batch):
    data = json.dumps(batch, allow_nan=False).encode()
    request = urllib.request.Request(validate_url(endpoint), data=data, method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    # Retries reuse the same event IDs and payload. Retry 429 and server errors.
    for attempt in range(3):
        try:
            with opener().open(request, timeout=10) as response:
                result = json.load(response)
                if result.get("origin") != "real":
                    raise RuntimeError("Collector requires real telemetry credentials")
                return result
        except urllib.error.HTTPError as exc:
            status = exc.code
            exc.close()
            if (status < 500 and status != 429) or attempt == 2:
                raise RuntimeError(f"Ingestion failed: HTTP {status}") from None
        except (OSError, urllib.error.URLError):
            if attempt == 2:
                raise RuntimeError("Ingestion unavailable") from None
        time.sleep(2 ** attempt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", default="http://127.0.0.1:8080/api/telemetry/ingest")
    parser.add_argument("--probe", default="http://127.0.0.1:8080/api/health")
    parser.add_argument("--source", default=re.sub(r"[^A-Za-z0-9_.-]", "-", socket.gethostname())[:80])
    parser.add_argument("--disk-path", default=".")
    parser.add_argument("--interval", type=int, default=30)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    token = os.environ.get("TELEMETRY_REAL_TOKEN", "")
    if len(token) < 32 or args.interval < 5:
        parser.error("Set TELEMETRY_REAL_TOKEN (at least 32 characters) and interval >= 5")
    validate_url(args.endpoint)
    validate_url(args.probe)
    while True:
        try:
            print(json.dumps(deliver(args.endpoint, token, collect(args.probe, args.source, args.disk_path))), flush=True)
        except RuntimeError as exc:
            print(str(exc), flush=True)
            if args.once:
                return 1
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
