"""Transactional queue admission and batch processing. A committed job is durable."""
import json
from uuid import uuid4

from app.telemetry.storage import pooled, prepare, reserve, persist


class RateLimited(Exception):
    pass


class QueueFull(Exception):
    pass


def rate_limit(settings, origin):
    # Fixed one-second windows, shared across replicas and both ingestion paths.
    with pooled(settings) as conn:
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
        if not row:
            raise RateLimited


def enqueue(settings, origin, batch):
    from psycopg.types.json import Jsonb
    rows = prepare(batch)
    job_id = uuid4()
    with pooled(settings) as conn:
        fresh, jobs = reserve(conn, origin, rows, job_id)
        if fresh:
            byte_count = len(json.dumps(fresh, ensure_ascii=True).encode())
            # Do all job/FK work before locking the hot shared capacity row.
            conn.execute("""
                INSERT INTO ingestion_jobs (id, origin, payload, event_count, byte_count)
                VALUES (%s,%s,%s,%s,%s)
            """, (job_id, origin, Jsonb(fresh), len(fresh), byte_count))
            conn.execute("SET CONSTRAINTS telemetry_identities_job_id_fkey IMMEDIATE")
            admitted = conn.execute("""
                UPDATE ingestion_capacity SET jobs=jobs+1, events=events+%s, bytes=bytes+%s
                WHERE singleton AND jobs+1<=%s AND events+%s<=%s AND bytes+%s<=%s
                RETURNING jobs
            """, (len(fresh), byte_count, settings.queue_max_jobs, len(fresh),
                  settings.queue_max_events, byte_count, settings.queue_max_bytes)).fetchone()
            if not admitted:
                raise QueueFull
    return {"origin": origin, "queued": len(fresh), "duplicates": len(batch.events)-len(fresh),
            "job_ids": jobs}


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
