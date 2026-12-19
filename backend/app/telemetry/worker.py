"""Run one or more independent workers; SIGTERM drains the current transaction."""
import argparse
import logging
import signal
from threading import Event
from uuid import UUID

from app.core.config import get_settings
from app.telemetry.queue import process_batch, requeue
from app.telemetry.storage import close_pools


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requeue", type=UUID, help="Replay a retained dead job using the same event IDs")
    args = parser.parse_args()
    settings = get_settings()
    if args.requeue:
        return 0 if requeue(settings, args.requeue) else 1
    stopped = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stopped.set())
    try:
        while not stopped.is_set():
            try:
                if not process_batch(settings):
                    stopped.wait(.2)
            except Exception:
                logging.warning("Queue transaction failed; retrying")
                stopped.wait(1)
    finally:
        close_pools()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
