"""Independent bounded detector; never runs correlation on API ingestion threads."""
import argparse
import logging
import signal
from threading import Event

from app.core.config import get_settings
from app.telemetry.storage import close_pools, pooled
from app.incidents.detection import process_detection


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requeue",type=int,help="Replay a retained failed detection event PK")
    args=parser.parse_args()
    cfg=get_settings().model_copy(update={"db_pool_size":2})
    if args.requeue is not None:
        with pooled(cfg) as conn:
            row=conn.execute("UPDATE detection_jobs SET dead=false,attempts=0,available_at=now() WHERE event_pk=%s AND dead RETURNING event_pk",(args.requeue,)).fetchone()
        return 0 if row else 1
    stopped=Event()
    for sig in (signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,lambda *_:stopped.set())
    try:
        while not stopped.is_set():
            try:
                if not process_detection(cfg):
                    stopped.wait(.25)
            except Exception:
                logging.warning("Detector database transaction failed; retrying")
                stopped.wait(1)
    finally:
        close_pools()
    return 0


if __name__=="__main__":
    raise SystemExit(main())
