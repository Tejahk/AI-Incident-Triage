"""Bounded deterministic incident detector, downstream of durable ingestion."""
from psycopg.types.json import Jsonb

from app.telemetry.storage import pooled


def signal(payload):
    """Return rule, title, severity (1=low, 4=critical), or None."""
    kind = payload["kind"]
    if kind == "log" and payload["severity"] in ("ERROR", "FATAL"):
        return ("error_log", "Application error", 4 if payload["severity"] == "FATAL" else 3)
    if kind == "trace":
        if payload["status"] == "error":
            return ("failed_trace", "Failed request span", 3)
        if payload["duration_ms"] >= 1000:
            return ("slow_trace", "Slow request span", 2)
    if kind == "metric":
        if payload["name"] == "memory.used" and payload["unit"] == "percent" and payload["value"] >= 90:
            return ("memory_pressure", "High memory utilization", 3)
        if payload["name"] == "disk.used" and payload["unit"] == "percent" and payload["value"] >= 90:
            return ("disk_pressure", "High disk utilization", 3)
        if payload["name"] == "http.probe.duration" and payload["unit"] == "ms" and payload["value"] >= 1000:
            return ("slow_probe", "Slow HTTP probe", 2)
    return None


def correlate(conn, event):
    event_pk, origin, source, observed_at, payload, trace = event
    finding = signal(payload)
    if not trace and not finding:
        return
    if trace:
        key = "trace:" + trace
        rule, title = "trace_correlation", "Trace anomaly"
    else:
        rule, title, _ = finding
        service = payload.get("attributes", {}).get("service.name") or source
        key = f"{rule}:{int(observed_at.timestamp()) // 300}:{source}:{len(service)}:{service}"
    if finding:
        incident_id = conn.execute("""
            INSERT INTO incidents(origin,correlation_key,rule,title,severity,first_seen,last_seen)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT(origin,correlation_key) DO UPDATE SET
              severity=greatest(incidents.severity,excluded.severity),
              first_seen=least(incidents.first_seen,excluded.first_seen),
              last_seen=greatest(incidents.last_seen,excluded.last_seen),
              updated_at=now()
            RETURNING id
        """, (origin,key,rule,title,finding[2],observed_at,observed_at)).fetchone()[0]
    else:
        row = conn.execute("SELECT id FROM incidents WHERE origin=%s AND correlation_key=%s", (origin,key)).fetchone()
        if not row:
            return
        incident_id = row[0]
    # The current observation always links, even when the historical lookback is full.
    conn.execute("""
        INSERT INTO incident_timeline(origin,incident_id,event_pk,action,actor,details)
        VALUES (%s,%s,%s,'evidence','detector',%s)
        ON CONFLICT DO NOTHING
    """, (origin,incident_id,event_pk,Jsonb({"rule": finding[0] if finding else "trace_context"})))
    first_seen = last_seen = observed_at
    if trace and finding:
        # Bounded indexed lookback for earlier spans/logs across sources; search can
        # retrieve all trace records even if the historical evidence limit is exceeded.
        earliest, latest = conn.execute("""
            WITH evidence AS (
                SELECT origin,id,observed_at FROM telemetry_events
                WHERE origin=%s AND telemetry_trace_key(payload)=%s
                ORDER BY id DESC LIMIT 100
            ), linked AS (
                INSERT INTO incident_timeline(origin,incident_id,event_pk,action,actor,details)
                SELECT origin,%s,id,'evidence','detector','{"rule":"trace_context"}'::jsonb
                FROM evidence ON CONFLICT DO NOTHING
            )
            SELECT min(observed_at),max(observed_at) FROM evidence
        """, (origin,trace,incident_id)).fetchone()
        if earliest is not None:
            first_seen = min(first_seen, earliest)
            last_seen = max(last_seen, latest)
    conn.execute("""
        UPDATE incidents SET first_seen=least(first_seen,%s),last_seen=greatest(last_seen,%s),updated_at=now()
        WHERE id=%s AND origin=%s
    """, (first_seen,last_seen,incident_id,origin))


def process_detection(settings):
    """One durable outbox item; single detector transaction coordinates correlation."""
    with pooled(settings) as conn:
        if not conn.execute("SELECT pg_try_advisory_xact_lock(746812040)").fetchone()[0]:
            return False
        event = conn.execute("""
            SELECT t.id,t.origin,t.source,t.observed_at,t.payload,telemetry_trace_key(t.payload),j.attempts
            FROM detection_jobs j JOIN telemetry_events t ON t.id=j.event_pk
            WHERE NOT j.dead AND j.available_at<=now()
            ORDER BY j.available_at,j.event_pk LIMIT 1 FOR UPDATE OF j SKIP LOCKED
        """).fetchone()
        if not event:
            return False
        try:
            with conn.transaction():
                correlate(conn,event[:-1])
        except Exception:
            attempts = event[-1]+1
            conn.execute("""
                UPDATE detection_jobs SET attempts=%s,dead=%s,
                    available_at=now()+(%s * interval '1 second') WHERE event_pk=%s
            """, (attempts,attempts>=5,min(60,2**attempts),event[0]))
        else:
            conn.execute("DELETE FROM detection_jobs WHERE event_pk=%s",(event[0],))
    return True
