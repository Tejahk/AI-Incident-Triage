"""Only for the manual GitHub-hosted benchmark job. No external load targets."""
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time

if __package__:
    from .benchmark_gate import PROFILES, evaluate
else:
    from benchmark_gate import PROFILES, evaluate

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "benchmark-reports"
K6_IMAGE = "grafana/k6:1.0.0"


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def run(args, *, capture=False, timeout=90, check=True, stdin=None):
    return subprocess.run(args, cwd=ROOT, text=True, input=stdin, check=check,
                          timeout=timeout, stdout=subprocess.PIPE if capture else None)


def sql(compose, statement, source):
    result = run(compose + ["exec", "-T", "db", "psql", "-X", "-qAt",
                           "-v", "ON_ERROR_STOP=1", "-v", "source=" + source,
                           "-U", "triage_ci", "-d", "triage_ci"],
                 stdin=statement, capture=True, timeout=15)
    return result.stdout.strip()


def reconcile(compose, source, stage):
    # No jobs are deleted or requeued to make the measurement pass. Poll a
    # bounded time and always save the final snapshot, even after k6 failure.
    deadline = time.monotonic() + 90
    statement = (ROOT / "loadtests" / "sql" / "ci-reconcile.sql").read_text()
    while True:
        snapshot = json.loads(sql(compose, statement, source))
        if snapshot["global_pending_jobs"] == 0 or time.monotonic() >= deadline:
            write_json(stage / "reconciliation.json", snapshot)
            return snapshot
        time.sleep(2)


def profile_run(compose, web, project, profile):
    stage = REPORTS / profile
    stage.mkdir()
    run_id = f"ci-{profile}-{secrets.token_hex(8)}"
    source = "load-" + run_id
    name = project + "-" + profile
    env = {"PROFILE": profile, "RUN_ID": run_id, "TARGET": "http://127.0.0.1:8080",
           "CONFIRM_AUTHORIZED": "YES", "P95_MS": "500", "CI_ACK_IDS": "1"}
    write_json(stage / "profile.json", {"source": source, "scheduled": PROFILES[profile], **env})
    args = ["docker", "run", "--rm", "--name", name,
            "--network", "container:" + web, "--user", f"{os.getuid()}:{os.getgid()}",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--mount", f"type=bind,source={ROOT / 'loadtests'},target=/scripts,readonly",
            "--mount", f"type=bind,source={stage},target=/reports",
            "-e", "TELEMETRY_SIMULATED_TOKEN"]
    for key, value in env.items():
        args += ["-e", f"{key}={value}"]
    try:
        exit_code = run(args + [K6_IMAGE, "run", "--console-output=/reports/console.log",
                               "/scripts/ci-ingestion.js"], timeout=100, check=False).returncode
    except subprocess.TimeoutExpired:
        exit_code = 124
    finally:
        run(["docker", "rm", "-f", name], check=False, timeout=15, capture=True)

    try:
        snapshot = reconcile(compose, source, stage)
    except (subprocess.SubprocessError, ValueError, KeyError):
        snapshot = {}
        write_json(stage / "reconciliation.json", {"error": "SQL reconciliation unavailable"})
    try:
        summary = json.loads((stage / "summary.json").read_text())
    except (OSError, ValueError):
        summary = {}
    console = (stage / "console.log").read_text() if (stage / "console.log").is_file() else ""
    gate = evaluate(profile, summary, console, snapshot, exit_code)
    write_json(stage / "gate.json", gate)
    print(json.dumps({k: v for k, v in gate.items() if not k.endswith("_ids")}), flush=True)
    return gate["passed"]


def main():
    if (os.getenv("GITHUB_ACTIONS") != "true" or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.getenv("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or os.getenv("GITHUB_REF") != "refs/heads/main"):
        raise SystemExit("Only manually dispatched main on a GitHub-hosted runner is permitted")
    suffix = os.environ["GITHUB_RUN_ID"] + "-" + os.environ["GITHUB_RUN_ATTEMPT"]
    if not re.fullmatch(r"[0-9]+-[0-9]+", suffix):
        raise SystemExit("Invalid CI run identity")
    project = "triage-ci-" + suffix
    # All credentials are ephemeral, never inherited from repository secrets.
    password, token = secrets.token_hex(32), secrets.token_hex(32)
    for value in (password, token):
        print("::add-mask::" + value, flush=True)
    os.environ.update(POSTGRES_DB="triage_ci", POSTGRES_USER="triage_ci",
                      POSTGRES_PASSWORD=password, TELEMETRY_SIMULATED_TOKEN=token,
                      TELEMETRY_REAL_TOKEN="", OPS_REAL_TOKEN="", OPS_SIMULATED_TOKEN="",
                      AI_PROVIDER="disabled", AI_ALLOW_REAL="false", AI_API_KEY="", AI_GEMINI_API_KEY="",
                      DB_POOL_SIZE="8", INGEST_CONCURRENCY="16", INGEST_RATE_PER_SECOND="600",
                      QUEUE_MAX_JOBS="5000", QUEUE_MAX_EVENTS="20000", QUEUE_MAX_BYTES="67108864",
                      WORKER_MAX_ATTEMPTS="5")
    compose = ["docker", "compose", "--env-file", "/dev/null", "-p", project,
               "-f", "compose.yaml", "-f", "loadtests/ci-compose.yaml"]
    REPORTS.mkdir(exist_ok=False)
    run_report = {"commit": os.getenv("GITHUB_SHA"), "runner": "ubuntu-latest",
                  "k6_image": K6_IMAGE, "origin": "simulated", "ai": "disabled",
                  "api_replicas": 2, "worker_replicas": 2, "ingest_rate_limit": 600,
                  "pool_size": 8, "inflight_per_api": 16,
                  "cpu_count": os.cpu_count(), "stages": {p: "not_run" for p in PROFILES}}
    write_json(REPORTS / "run.json", run_report)
    success = False
    try:
        run(["docker", "pull", K6_IMAGE], timeout=90)
        run(compose + ["up", "--build", "-d", "--wait", "--wait-timeout", "150",
                       "--scale", "api=2", "--scale", "worker=2"], timeout=420)
        web = run(compose + ["ps", "-q", "web"], capture=True).stdout.strip()
        if not re.fullmatch(r"[0-9a-f]{12,64}", web):
            raise RuntimeError("No isolated web container")
        internal = run(["docker", "network", "inspect", project + "_default",
                        "--format", "{{.Internal}}"], capture=True).stdout.strip()
        bindings = json.loads(run(["docker", "inspect", web, "--format",
                                   "{{json .HostConfig.PortBindings}}"], capture=True).stdout)
        if internal != "true" or bindings:
            raise RuntimeError("CI network is not isolated")
        for profile in PROFILES:
            run_report["stages"][profile] = "running"
            write_json(REPORTS / "run.json", run_report)
            try:
                passed = profile_run(compose, web, project, profile)
            except Exception:
                run_report["stages"][profile] = "failed"
                write_json(REPORTS / "run.json", run_report)
                raise
            run_report["stages"][profile] = "passed" if passed else "failed"
            write_json(REPORTS / "run.json", run_report)
            if not passed:
                break
        success = all(s == "passed" for s in run_report["stages"].values())
    finally:
        try:
            status = run(compose + ["ps", "-a", "--format", "json"], capture=True, check=False)
            # Only service status, never compose config/inspect (which contain env secrets).
            (REPORTS / "compose-status.jsonl").write_text(status.stdout)
        finally:
            cleanup = run(compose + ["down", "--volumes", "--remove-orphans"], check=False, timeout=60)
            run_report["cleanup_exit"] = cleanup.returncode
            write_json(REPORTS / "run.json", run_report)
            success = success and cleanup.returncode == 0
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
