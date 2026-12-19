"""Single bounded inference worker; no database connection held during inference."""
import asyncio
import logging
import signal
from threading import Event

from app.analysis.provider import analyze, Outcome
from app.analysis.storage import claim, finish
from app.core.config import get_settings
from app.telemetry.storage import close_pools


async def process_one(cfg):
    job = claim(cfg)
    if not job:
        return False
    try:
        outcome = await analyze(cfg, job["provider"], job["requested_model"], job["evidence"], job["origin"])
    except Exception:
        # Never log provider responses, credentials, exception content or evidence.
        outcome = Outcome("failed", error="analysis_internal_error")
    finish(cfg, job, outcome)
    return True


def main():
    cfg = get_settings().model_copy(update={"db_pool_size": 2, "ingest_concurrency": 4})
    stopped = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stopped.set())
    try:
        while not stopped.is_set():
            try:
                if not asyncio.run(process_one(cfg)):
                    stopped.wait(.5)
            except Exception:
                logging.warning("Analysis worker storage failure")
                stopped.wait(1)
    finally:
        close_pools()


if __name__ == "__main__":
    main()
