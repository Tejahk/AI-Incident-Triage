"""Transactional queue admission and batch processing. A committed job is durable."""
import json

import psycopg
from psycopg.types.json import Jsonb
from uuid import uuid4

from app.telemetry.storage import EventConflict, pooled, prepare, persist


class RateLimited(Exception):
    pass


class QueueFull(Exception):
    pass


def rate_limit(settings, origin):
    # Fixed one-second windows, shared across replicas and both ingestion paths.
    with pooled(settings) as conn:
        # A single atomic UPSERT does not need a separate BEGIN/COMMIT trip.
        # Autocommit releases the shared rate-row lock as the statement finishes.
        # Restore the pooled connection's transactional default even on failure.
        conn.autocommit = True
        try:
            row = conn.execute("""
            INSERT INTO ingestion_rate (origin, window_start, requests)
            VALUES (%s, date_trunc('second', clock_timestamp()), 1)
            ON CONFLICT (origin) DO UPDATE SET
              requests=CASE WHEN ingestion_rate.window_start<excluded.window_start
                            THEN 1 ELSE ingestion_rate.requests+1 END,
              window_start=greatest(ingestion_rate.window_start, excluded.window_start)
            WHERE ingestion_rate.window_start<excluded.window_start
               OR ingestion_rate.requests<%s
            RETURNING requests
            """, (origin, settings.ingest_rate_per_second)).fetchone()
        finally:
            conn.autocommit = False
        if not row:
            raise RateLimited


def enqueue(settings, origin, batch):
    rows = prepare(batch)
    # Preserve the exact previous byte-budget calculation even for partially new batches.
    rows_with_sizes = [
        {**row, "byte_size": len(json.dumps(row, ensure_ascii=True).encode())}
        for row in rows
    ]
    with pooled(settings) as conn:
        # One server-side atomic statement: no client round trips while holding
        # the shared capacity row; success is returned only after implicit commit.
        conn.autocommit = True
        try:
            result = conn.execute("""
                SELECT admit_telemetry_batch(%s,%s,%s,%s,%s,%s)
            """, (origin, uuid4(), Jsonb(rows_with_sizes), settings.queue_max_jobs,
                  settings.queue_max_events, settings.queue_max_bytes)).fetchone()[0]
        except psycopg.Error as exc:
            if exc.sqlstate == "P1001":
                raise QueueFull from None
            if exc.sqlstate == "P1002":
                raise EventConflict from None
            raise
        finally:
            conn.autocommit = False
    return {"origin": origin, "queued": result["queued"],
            "duplicates": len(batch.events)-result["queued"],
            "job_ids": sorted(result["job_ids"])}


WORKER_BATCH_JOBS = 8


def mark_failed(conn, job, settings):
    job_id, _, _, attempts, _, _ = job
    attempts += 1
    dead = attempts >= settings.worker_max_attempts
    conn.execute("""
        UPDATE ingestion_jobs SET attempts=%s, state=%s, last_error='materialization_failed',
          available_at=now()+(%s * interval '1 second'),
          finished_at=CASE WHEN %s THEN now() ELSE NULL END WHERE id=%s
    """, (attempts, "dead" if dead else "pending", min(60, 2**attempts), dead, job_id))


def process_batch(settings, limit=WORKER_BATCH_JOBS):
    """Claim at most eight jobs, bulk-write by origin, isolate failures by job.

    Every completed job and its events/capacity update commit together.
    The outer transaction retains all locks until commit or rollback.
    """
    if not 1 <= limit <= WORKER_BATCH_JOBS:
        raise ValueError("Invalid worker batch size")
    with pooled(settings) as conn:
        jobs = conn.execute("""
            SELECT id, origin, payload, attempts, event_count, byte_count
            FROM ingestion_jobs WHERE state='pending' AND available_at<=now()
            ORDER BY available_at, accepted_at, id FOR UPDATE SKIP LOCKED LIMIT %s
        """, (limit,)).fetchall()
        if not jobs:
            return 0
        completed = []
        # Origins never mix at persistence boundaries.
        for origin in sorted({job[1] for job in jobs}):
            group = [job for job in jobs if job[1] == origin]
            try:
                with conn.transaction():
                    persist(conn, origin, [row for job in group for row in job[2]])
                completed.extend(group)
            except Exception:
                # Roll back the entire failed group before isolating poison jobs.
                if len(group) == 1:
                    mark_failed(conn, group[0], settings)
                    continue
                for job in group:
                    try:
                        with conn.transaction():
                            persist(conn, origin, job[2])
                    except Exception:
                        mark_failed(conn, job, settings)
                    else:
                        completed.append(job)
        if completed:
            conn.execute("""
                UPDATE ingestion_jobs SET state='completed', attempts=attempts+1,
                    payload=NULL, finished_at=now(), last_error=NULL WHERE id=ANY(%s)
            """, ([job[0] for job in completed],))
            conn.execute("""
                UPDATE ingestion_capacity SET jobs=jobs-%s, events=events-%s, bytes=bytes-%s WHERE singleton
            """, (len(completed), sum(job[4] for job in completed), sum(job[5] for job in completed)))
    return len(jobs)


def process_one(settings):
    return bool(process_batch(settings, limit=1))


def requeue(settings, job_id):
    with pooled(settings) as conn:
        return bool(conn.execute("""
            UPDATE ingestion_jobs SET state='pending', attempts=0, available_at=now(),
                finished_at=NULL, last_error=NULL WHERE id=%s AND state='dead' RETURNING id
        """, (job_id,)).fetchone())


def job_status(settings, origin, job_id):
    with pooled(settings) as conn:
        row = conn.execute("""
            SELECT state, event_count, attempts, accepted_at, finished_at, last_error
            FROM ingestion_jobs WHERE origin=%s AND id=%s
        """, (origin, job_id)).fetchone()
    return dict(zip(("state","events","attempts","accepted_at","finished_at","last_error"), row)) if row else None


def monitor(settings, origin):
    with pooled(settings) as conn:
        row = conn.execute("""
            SELECT count(*) FILTER (WHERE state='pending'),
                count(*) FILTER (WHERE state='dead'),
                count(*) FILTER (WHERE state='completed'),
                coalesce(sum(event_count) FILTER (WHERE state='completed'),0),
                coalesce(sum(event_count) FILTER (WHERE state='completed'
                    AND finished_at>=now()-interval '60 seconds'),0),
                avg(extract(epoch FROM (finished_at-accepted_at))*1000) FILTER (WHERE state='completed'),
                max(extract(epoch FROM (now()-accepted_at))) FILTER (WHERE state='pending')
            FROM ingestion_jobs WHERE origin=%s
        """, (origin,)).fetchone()
        keys = ("pending_jobs","dead_jobs","completed_jobs","completed_events",
                "completed_events_last_60s","mean_completion_latency_ms","oldest_pending_seconds")
        result = {"origin": origin, **dict(zip(keys, row))}
        result["completion_events_per_second_60s"] = float(result["completed_events_last_60s"])/60
        capacity = conn.execute("SELECT jobs,events,bytes FROM ingestion_capacity WHERE singleton").fetchone()
        result["global_outstanding"] = dict(zip(("jobs","events","bytes"), capacity))
    return result
