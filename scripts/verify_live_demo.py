"""Loopback-only browser verification. The provider transport is a test fixture."""
import argparse
from contextlib import asynccontextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
WEB = "http://127.0.0.1:8092"
API = "http://127.0.0.1:8093"


def fixture_server():
    sys.path.insert(0, str(ROOT / "backend"))
    import uvicorn
    from pydantic import SecretStr
    from unittest.mock import patch
    from app.analysis.provider import mock
    from app.public_demo.main import DemoSettings, create_app

    class AlternatingQuota:
        calls = 0

        @asynccontextmanager
        async def admit(self, progress=None):
            self.calls += 1
            yield "allowed" if self.calls % 2 else "quota_exhausted"

    async def simulated_transport(cfg, endpoint, body, headers, **kwargs):
        assert endpoint.startswith("https://generativelanguage.googleapis.com/")
        evidence = json.loads(body["contents"][0]["parts"][0]["text"])["evidence"]
        return {"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":mock(evidence)}]}}],
                "modelVersion":"gemini-test-fixture","usageMetadata":{"promptTokenCount":7,"candidatesTokenCount":8}}

    cfg = DemoSettings(key=SecretStr("fixture-not-a-real-key"), enabled=True, origin=WEB)
    # No real provider connection or quota/account access.
    with patch("app.analysis.provider.post_json", side_effect=simulated_transport):
        uvicorn.run(create_app(cfg, AlternatingQuota()), host="127.0.0.1", port=8093, access_log=False)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


def verify(artifact, chromium, backend_python, screenshots=None):
    from playwright.sync_api import sync_playwright
    if not (artifact / "index.html").exists() or "connect-src "+API not in (artifact / "index.html").read_text():
        raise SystemExit("Build an experimental loopback artifact first")
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 8092), partial(QuietHandler, directory=str(artifact)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    proc = subprocess.Popen([str(backend_python), str(Path(__file__)), "--fixture-server", "--confirm-disposable"],
                            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            if proc.poll() is not None:
                raise RuntimeError("Fixture service failed")
            try:
                with urlopen(API + "/docs", timeout=0.5):
                    pass
            except OSError as exc:
                if getattr(exc, "code", None) == 404:
                    break
                time.sleep(0.1)
        else:
            raise RuntimeError("Fixture service did not start")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=chromium, args=["--no-sandbox"])
            try:
                for width,height,scenario,title in (
                    (1440,900,"db_timeout","Database timeout"),
                    (400,689,"memory_pressure","Memory pressure"),
                    (440,956,"service_cascade","Cascading service failure"),
                ):
                    p = browser.new_page(viewport={"width":width,"height":height})
                    p.add_init_script("window.cspViolations=[]; document.addEventListener('securitypolicyviolation',e=>window.cspViolations.push(e.violatedDirective));")
                    posts, readiness, unexpected, errors, readiness_preflights = [], [], [], [], []
                    # Capture actual Chromium preflights, not just fetch init.
                    cdp = p.context.new_cdp_session(p)
                    cdp.send("Network.enable")
                    def network(event):
                        if event["request"]["url"] == API+"/v1/ready" and event["request"]["method"] == "OPTIONS":
                            readiness_preflights.append(event)
                    cdp.on("Network.requestWillBeSent", network)
                    def route(r):
                        req=r.request
                        if req.url.startswith(WEB+"/"):
                            r.continue_()
                        elif req.url == API+"/v1/ready" and req.method=="GET":
                            readiness.append(req.method)
                            assert not req.post_data and "authorization" not in req.headers and "cookie" not in req.headers
                            assert "referer" not in req.headers and "content-type" not in req.headers
                            p.get_by_role("status").filter(has_text="Quota-free readiness checks").wait_for()
                            # First desktop request reproduces a sleeping edge's
                            # 502 without CORS. No database/provider call occurs.
                            if width==1440 and len(readiness)==1:
                                r.fulfill(status=502,headers={"x-render-routing":"no-deploy"},body="fixture cold start")
                            else:
                                r.continue_()
                        elif req.url == API+"/v1/analyze" and req.method in {"POST","OPTIONS"}:
                            if req.method=="POST":
                                posts.append(json.loads(req.post_data))
                                assert "authorization" not in req.headers and "cookie" not in req.headers
                                assert "referer" not in req.headers
                                p.get_by_role("status").filter(has_text="Waiting for Gemini").wait_for()
                            r.continue_()
                        else:
                            unexpected.append(req.url)
                            r.abort()
                    p.route("**/*",route)
                    p.on("pageerror",lambda error:errors.append(str(error)))
                    p.goto(WEB)
                    p.get_by_text("EXPERIMENTAL DEMO",exact=True).wait_for()
                    assert not posts and not readiness
                    if scenario!="db_timeout":
                        p.get_by_label("Scenario",exact=True).select_option(scenario)
                        p.get_by_role("button",name="Start scenario").click()
                    p.get_by_role("button",name=re.compile(r"^#\d+ "+title+"$")).click()
                    p.get_by_role("button",name="Open analysis").click()
                    assert not posts and not readiness
                    p.get_by_role("button",name="Request Gemini analysis").click()
                    p.get_by_text("GENUINE GEMINI INFERENCE · UNVERIFIED HYPOTHESES",exact=True).wait_for()
                    assert p.get_by_text("gemini-test-fixture",exact=True).is_visible()
                    assert p.get_by_text("7 / 8",exact=True).is_visible()
                    if screenshots:
                        p.locator(".analysis-result .origin-banner").scroll_into_view_if_needed()
                        p.screenshot(path=str(screenshots/f"{width}x{height}-analysis.png"))
                    citation=p.locator(".hypotheses").first.get_by_role("button",name=re.compile(r"^Event #")).first
                    ident=int(re.search(r"Event #(\d+)",citation.inner_text()).group(1))
                    original=p.locator(".timeline > li").filter(has_text=re.compile(rf"Event #{ident} ·"))
                    citation.press("Enter")
                    destination=p.get_by_role("region",name=f"Cited evidence event #{ident}")
                    destination.get_by_text("Telemetry evidence",exact=True).wait_for()
                    assert destination.locator("pre").inner_text()==original.locator("pre").text_content()
                    assert destination.evaluate("(el)=>document.activeElement===el && el.querySelector('details').open && el.querySelector('h4').getBoundingClientRect().top>=0 && el.querySelector('h4').getBoundingClientRect().bottom<=innerHeight")
                    recommendation=p.locator(".hypotheses").last.get_by_role("button",name=re.compile(r"^Event #")).first
                    rec_id=int(re.search(r"Event #(\d+)",recommendation.inner_text()).group(1))
                    for _ in range(2):
                        recommendation.press("Enter")
                        rec_destination=p.get_by_role("region",name=f"Cited evidence event #{rec_id}")
                        rec_destination.get_by_text("Telemetry evidence",exact=True).wait_for()
                        assert rec_destination.evaluate("(el)=>document.activeElement===el && el.querySelector('details').open")
                    if screenshots:
                        p.screenshot(path=str(screenshots/f"{width}x{height}-citation.png"))
                    p.get_by_label("Review notes").fill("Verified fixture evidence")
                    p.get_by_role("button",name="Accept analysis review").click()
                    p.get_by_text("Verified fixture evidence",exact=False).wait_for()
                    p.get_by_role("button",name="Request Gemini analysis").click()
                    p.get_by_text("MOCK RESPONSE · NO MODEL INFERENCE",exact=True).wait_for()
                    p.get_by_text("Deterministic mock fallback:",exact=False).wait_for()
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    assert posts==[{"scenario":scenario},{"scenario":scenario}]
                    assert len(readiness)==(3 if width==1440 else 2)
                    assert not readiness_preflights
                    assert not unexpected and not errors
                    assert p.evaluate("window.cspViolations")==[]
                    print(f"PASS {width}x{height}: readiness, one POST per click, stubbed model contract, citation, review and quota fallback",flush=True)
                    p.close()
            finally:
                browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        server.shutdown()
        server.server_close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--confirm-disposable",action="store_true")
    parser.add_argument("--fixture-server",action="store_true",help=argparse.SUPPRESS)
    parser.add_argument("--artifact",type=Path)
    parser.add_argument("--chromium")
    parser.add_argument("--screenshots",type=Path)
    parser.add_argument("--backend-python",type=Path,default=ROOT/"backend/.venv/bin/python")
    args=parser.parse_args()
    if not args.confirm_disposable:
        parser.error("Explicitly confirm a loopback-only fixture test")
    if args.fixture_server:
        fixture_server()
    elif args.artifact:
        verify(args.artifact,args.chromium,args.backend_python,args.screenshots)
    else:
        parser.error("--artifact required")
