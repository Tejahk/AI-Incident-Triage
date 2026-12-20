"""Capture isolated simulated smoke UI and static demo; requires Playwright Chromium."""
import argparse
import traceback
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from smoke_workflow import credentials


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-port", type=int, default=8080)
    parser.add_argument("--demo-port", type=int, default=8090)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chromium", help="Optional local Chromium executable")
    parser.add_argument("--confirm-disposable", action="store_true")
    args = parser.parse_args()
    if not args.confirm_disposable or not all(1024 <= p <= 65535 for p in (args.live_port,args.demo_port)):
        parser.error("Use only an explicitly confirmed disposable simulated stack")
    _, token, _ = credentials(args.env_file)
    args.output.mkdir(parents=True, exist_ok=True)
    live_address = f"http://127.0.0.1:{args.live_port}"
    demo_address = f"http://127.0.0.1:{args.demo_port}"

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            for name, width, height in (("desktop", 1440, 900), ("mobile", 400, 689)):
                page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
                errors = []
                page.on("pageerror", lambda _: errors.append("page error"))
                # Never navigate or send a credential to anything except local ports.
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(live_address+"/") or route.request.url.startswith(demo_address+"/") else route.abort())
                page.goto(live_address)
                page.get_by_text("Connected", exact=True).wait_for()
                page.get_by_label("Operator token").fill(token)
                page.get_by_role("button", name="Sign in", exact=True).click()
                incident = page.get_by_role("button", name="#1 Trace anomaly")
                incident.wait_for()
                if not page.evaluate("document.documentElement.scrollWidth <= innerWidth"):
                    raise RuntimeError("Incident register viewport overflow")
                if name == "desktop":
                    page.screenshot(path=args.output / "live-incidents-desktop.png", full_page=True)
                incident.click()
                page.get_by_role("button", name="Open analysis").click()
                page.get_by_text("MOCK RESPONSE · NO MODEL INFERENCE", exact=True).wait_for()
                page.get_by_text("Automated smoke fixture acceptance only;", exact=False).wait_for()
                if not page.evaluate("document.documentElement.scrollWidth <= innerWidth") or errors:
                    raise RuntimeError("Live detail layout or browser error")
                page.screenshot(path=args.output / f"live-analysis-{name}.png", full_page=True)
                page.close()

                demo = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
                unexpected = []
                demo_errors = []
                demo.on("pageerror", lambda _: demo_errors.append("page error"))

                def static_only(route):
                    url = urlsplit(route.request.url)
                    if not route.request.url.startswith(demo_address + "/") or url.path.startswith("/api/"):
                        unexpected.append("unexpected request")
                        route.abort()
                    else:
                        route.continue_()

                demo.route("**/*", static_only)
                demo.goto(demo_address)
                demo.get_by_text("DETERMINISTIC DEMO", exact=True).wait_for()
                demo.get_by_role("button", name="View incident", exact=True).click()
                demo.get_by_role("button", name="Open analysis").click()
                demo.get_by_role("button", name="Request analysis").click()
                demo.get_by_text("MOCK RESPONSE · NO MODEL INFERENCE", exact=True).wait_for()
                demo.get_by_label("Review notes").fill("Deterministic demo browser check.")
                demo.get_by_role("button", name="Accept analysis review").click()
                demo.get_by_text("Deterministic demo browser check.", exact=False).wait_for()
                if not demo.evaluate("document.documentElement.scrollWidth <= innerWidth") or unexpected or demo_errors:
                    raise RuntimeError("Static demo layout, request or browser error")
                demo.evaluate("window.scrollTo(0, 0)")
                demo.screenshot(path=args.output / f"demo-{name}.png", full_page=True)
                demo.close()
                print(f"PASS: live and static demo at {width}x{height}; no page overflow or unexpected demo requests")
        finally:
            browser.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Browser exceptions can include fill() arguments. Never print them.
        lines = [f.lineno for f in traceback.extract_tb(error.__traceback__) if f.filename == __file__]
        raise SystemExit("Capture failed at lines " + str(lines) + "; inspect only the disposable environment.") from None
