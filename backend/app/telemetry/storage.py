import atexit
import hashlib
import json
from contextlib import contextmanager
from threading import Lock

import psycopg
from psycopg_pool import ConnectionPool
from psycopg.types.json import Jsonb

from app.core.config import Settings
from app.telemetry.models import Batch


class EventConflict(Exception):
    pass


def connection_kwargs(settings: Settings):
    return dict(host=settings.db_host, port=settings.db_port, dbname=settings.db_name,
                user=settings.db_user, password=settings.db_password.get_secret_value(),
                connect_timeout=3, options="-c statement_timeout=5000 -c lock_timeout=3000")


def connect(settings: Settings):
    """Unpooled connection for migrations and administrative operations."""
    return psycopg.connect(**connection_kwargs(settings))


_pools = {}
_lock = Lock()


@contextmanager
def pooled(settings: Settings, namespace="ingestion"):
    kwargs = connection_kwargs(settings)
    key = pool_key(settings, namespace)
    with _lock:
        if key not in _pools:
            _pools[key] = ConnectionPool(kwargs=kwargs, min_size=0, max_size=settings.db_pool_size,
                                         max_waiting=settings.ingest_concurrency, timeout=1, open=True)
        pool = _pools[key]
    with pool.connection(timeout=1) as conn:
        yield conn


def pool_key(settings, namespace="ingestion"):
    return (namespace, *connection_kwargs(settings).values(), settings.db_pool_size, settings.ingest_concurrency)


def pool_stats(settings):
    # No connection acquisition and no credential-bearing pool keys in the response.
    with _lock:
        pool = _pools.get(pool_key(settings))
        return pool.get_stats() if pool else {}


def close_pools():
    with _lock:
        for pool in _pools.values():
            pool.close()
        _pools.clear()


atexit.register(close_pools)


def prepare(batch: Batch):
    unique = {}
    for event in batch.events:
        payload = event.model_dump(mode="json")
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()
        ).hexdigest()
        key = (event.source, str(event.event_id))
        if key in unique and unique[key]["fingerprint"] != digest:
            raise EventConflict
        unique[key] = {"source": key[0], "event_id": key[1], "kind": event.kind,
                       "observed_at": payload["timestamp"], "payload": payload, "fingerprint": digest}
    return [unique[k] for k in sorted(unique)]


def reserve(conn, origin, rows, job_id=None):
    # Identity reservations are shared by synchronous and queued paths.
    inserted = conn.execute("""
        INSERT INTO telemetry_identities (origin, source, event_id, fingerprint, job_id)
        SELECT %s, r.source, r.event_id, r.fingerprint, %s
        FROM jsonb_to_recordset(%s) AS r(source text, event_id uuid, fingerprint text)
        ORDER BY r.source, r.event_id
        ON CONFLICT DO NOTHING RETURNING source, event_id
    """, (origin, job_id, Jsonb(rows))).fetchall()
    fresh = {(source, str(event_id)) for source, event_id in inserted}
    if len(fresh) == len(rows):
        return rows, [str(job_id)] if job_id else []
    existing = conn.execute("""
        SELECT i.source, i.event_id, i.fingerprint, i.job_id
        FROM telemetry_identities i
        JOIN jsonb_to_recordset(%s) AS r(source text, event_id uuid)
          ON i.source=r.source AND i.event_id=r.event_id
        WHERE i.origin=%s
    """, (Jsonb(rows), origin)).fetchall()
    fingerprints = {(source, str(event_id)): (digest, job) for source, event_id, digest, job in existing}
    jobs = set()
    for row in rows:
        digest, job = fingerprints[(row["source"], row["event_id"])]
        if digest != row["fingerprint"]:
            raise EventConflict
        if job:
            jobs.add(str(job))
    return [row for row in rows if (row["source"], row["event_id"]) in fresh], sorted(jobs)


def persist(conn, origin, rows):
    return len(conn.execute("""
        INSERT INTO telemetry_events (origin, source, event_id, kind, observed_at, payload, fingerprint)
        SELECT %s, source, event_id, kind, observed_at, payload, fingerprint
        FROM jsonb_to_recordset(%s) AS r(source text, event_id uuid, kind text,
          observed_at timestamptz, payload jsonb, fingerprint text)
        ORDER BY source, event_id
        ON CONFLICT (origin, source, event_id) DO NOTHING RETURNING id
    """, (origin, Jsonb(rows))).fetchall())


def store_batch(settings: Settings, origin: str, batch: Batch) -> tuple[int, int]:
    rows = prepare(batch)
    with pooled(settings) as conn:
        reserve(conn, origin, rows)
        inserted = persist(conn, origin, rows)
    return inserted, len(batch.events) - inserted
