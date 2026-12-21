"""Fail closed on an unexpected static demo CSP or inference origin."""
import argparse
from html.parser import HTMLParser
from pathlib import Path

LIVE_ORIGIN = "https://ai-incident-triage-gemini.onrender.com"


class PolicyParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.policies = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and attrs.get("http-equiv", "").lower() == "content-security-policy":
            self.policies.append(attrs.get("content", ""))


def verify(root: Path, mode: str):
    parser = PolicyParser()
    parser.feed((root / "index.html").read_text(encoding="utf-8"))
    expected_origin = LIVE_ORIGIN if mode == "live-gemini" else "'none'"
    expected = {
        "default-src 'none'", "script-src 'self'", "style-src 'self'", "font-src 'self'",
        "img-src 'self' data:", f"connect-src {expected_origin}", "base-uri 'none'",
        "form-action 'none'", "object-src 'none'",
    }
    if len(parser.policies) != 1:
        raise ValueError("Expected exactly one CSP")
    directives = [d.strip() for d in parser.policies[0].split(";") if d.strip()]
    if len(directives) != len(expected) or set(directives) != expected:
        raise ValueError("Unexpected demo CSP")
    scripts = list(root.rglob("*.js"))
    if not scripts:
        raise ValueError("No compiled scripts")
    endpoint_present = any(LIVE_ORIGIN.encode() in path.read_bytes() for path in scripts)
    if endpoint_present != (mode == "live-gemini"):
        raise ValueError("Unexpected compiled inference origin")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("offline", "live-gemini"), required=True)
    parser.add_argument("artifact", type=Path)
    args = parser.parse_args()
    verify(args.artifact, args.mode)
    print(f"PASS {args.mode} artifact policy and endpoint")
