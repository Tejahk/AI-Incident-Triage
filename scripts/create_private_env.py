"""Generate a new simulated-only deployment environment, without printing secrets."""
import argparse
import os
from pathlib import Path
import secrets


def create(path, *, smoke=False):
    values = {
        "POSTGRES_DB": "triage", "POSTGRES_USER": "triage",
        "POSTGRES_PASSWORD": secrets.token_hex(32),
        "TELEMETRY_REAL_TOKEN": "",
        "TELEMETRY_SIMULATED_TOKEN": secrets.token_hex(32),
        "OPS_REAL_TOKEN": secrets.token_hex(32) if smoke else "",
        "OPS_SIMULATED_TOKEN": secrets.token_hex(32),
        "DB_POOL_SIZE": "4", "INGEST_CONCURRENCY": "8",
        "INGEST_RATE_PER_SECOND": "25", "QUEUE_MAX_JOBS": "100",
        "QUEUE_MAX_EVENTS": "1000", "QUEUE_MAX_BYTES": "4194304",
        "WORKER_MAX_ATTEMPTS": "5", "AI_PROVIDER": "mock",
        "AI_ALLOW_REAL": "false", "AI_API_KEY": "", "AI_GEMINI_API_KEY": "",
        "AI_TIMEOUT_SECONDS": "15",
    }
    # Refuse overwrite and use restrictive permissions on POSIX at creation.
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        file.writelines(f"{key}={value}\n" for key, value in values.items())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".env.private"))
    parser.add_argument("--smoke", action="store_true", help="Enable temporary real-operator scope for isolation checks only")
    args = parser.parse_args()
    if args.output.name not in {".env.private", ".env.smoke"}:
        parser.error("Use an ignored .env.private or .env.smoke filename")
    try:
        create(args.output, smoke=args.smoke)
    except OSError:
        parser.exit(1, "Could not create a new private env file; existing files are not overwritten.\n")
    print("Private environment created. Keep the file private and use it only for a new database.")


if __name__ == "__main__":
    main()
