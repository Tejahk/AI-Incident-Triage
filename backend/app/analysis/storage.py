"""Durable bounded analysis jobs, immutable evidence and scoped review."""
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.analysis.evidence import snapshot
from app.incidents.operations import NotFound, InvalidTransition
from app.telemetry.storage import pooled

COLUMNS = """id,origin,incident_id,provider,requested_model,model,status,inference_kind,
    evidence,result,error_code,attempts,provider_attempts,latency_ms,input_tokens,output_tokens,
    created_at,finished_at,review_status,review_notes,reviewed_at,reviewer"""


class Disabled(Exception):
    pass


class QueueFull(Exception):
    pass


def require_incident(conn, origin, incident_id):
    if not conn.execute("SELECT 1 FROM incidents WHERE origin=%s AND id=%s",(origin,incident_id)).fetchone():
        raise NotFound


def enqueue(cfg, origin, incident_id):
    with pooled(cfg, namespace="operations") as conn, conn.cursor(row_factory=dict_row) as cur:
        require_incident(conn, origin, incident_id)
        if cfg.ai_provider == "disabled" or (cfg.ai_provider == "openai" and origin == "real" and not cfg.ai_allow_real):
            raise Disabled
        # Nonwaiting shared admission across horizontally scaled API processes.
        if not conn.execute("SELECT pg_try_advisory_xact_lock(746812041)").fetchone()[0]:
            raise QueueFull
        active = cur.execute("SELECT "+COLUMNS+" FROM incident_analyses WHERE origin=%s AND incident_id=%s AND status IN ('pending','running')",(origin,incident_id)).fetchone()
        if active:
            return active
        if conn.execute("SELECT count(*) FROM incident_analyses WHERE status IN ('pending','running')").fetchone()[0] >= 20:
            raise QueueFull
        if conn.execute("SELECT count(*) FROM incident_analyses WHERE origin=%s AND created_at>=now()-interval '1 minute'",(origin,)).fetchone()[0] >= 10:
            raise QueueFull
        rows = cur.execute("""
            SELECT l.event_pk,t.source,t.kind,t.payload FROM incident_timeline l
            JOIN telemetry_events t ON t.origin=l.origin AND t.id=l.event_pk
            WHERE l.origin=%s AND l.incident_id=%s
            ORDER BY l.id DESC LIMIT 20
        """,(origin,incident_id)).fetchall()
        evidence = snapshot(rows)
        return cur.execute("""
            INSERT INTO incident_analyses(origin,incident_id,provider,requested_model,evidence)
            VALUES (%s,%s,%s,%s,%s) RETURNING """+COLUMNS,
            (origin,incident_id,cfg.ai_provider,cfg.ai_model if cfg.ai_provider=="openai" else "deterministic-mock",Jsonb(evidence))).fetchone()


def history(cfg, origin, incident_id, before, limit):
    with pooled(cfg, namespace="operations") as conn, conn.cursor(row_factory=dict_row) as cur:
        require_incident(conn, origin, incident_id)
        rows = cur.execute("SELECT "+COLUMNS+""" FROM incident_analyses
            WHERE origin=%s AND incident_id=%s AND (%s::bigint IS NULL OR id<%s)
            ORDER BY id DESC LIMIT %s""",(origin,incident_id,before,before,limit+1)).fetchall()
        enabled = cfg.ai_provider != "disabled" and (cfg.ai_provider!="openai" or origin!="real" or cfg.ai_allow_real)
        return {"items": rows[:limit], "next_cursor": rows[limit-1]["id"] if len(rows)>limit else None,
                "enabled": enabled, "configured_provider": cfg.ai_provider}


def review(cfg, origin, incident_id, analysis_id, decision, notes):
    with pooled(cfg, namespace="operations") as conn, conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute("SELECT status,review_status FROM incident_analyses WHERE origin=%s AND incident_id=%s AND id=%s FOR UPDATE",(origin,incident_id,analysis_id)).fetchone()
        if not row:
            raise NotFound
        if row["status"] not in ("completed","abstained") or row["review_status"] != "pending":
            raise InvalidTransition
        return cur.execute("""
            UPDATE incident_analyses SET review_status=%s,review_notes=%s,reviewed_at=now(),reviewer=%s
            WHERE origin=%s AND incident_id=%s AND id=%s RETURNING """+COLUMNS,
            (decision,notes,"operator:"+origin,origin,incident_id,analysis_id)).fetchone()


def claim(cfg):
    with pooled(cfg, namespace="analysis") as conn, conn.cursor(row_factory=dict_row) as cur:
        # An expired lease is retained as an explicit failure, not silently retried:
        # provider usage/cost from a crashed request cannot be known.
        conn.execute("""
            UPDATE incident_analyses SET status='failed',error_code='worker_lease_expired',
                lease_until=NULL,finished_at=now()
            WHERE status='running' AND lease_until<now()
        """)
        row = cur.execute("""
            SELECT id FROM incident_analyses WHERE status='pending'
            ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED
        """).fetchone()
        if not row:
            return None
        return cur.execute("""
            UPDATE incident_analyses SET status='running',attempts=attempts+1,
                lease_until=now()+interval '90 seconds' WHERE id=%s RETURNING """+COLUMNS,
            (row["id"],)).fetchone()


def finish(cfg, job, outcome):
    with pooled(cfg, namespace="analysis") as conn:
        result = conn.execute("""
            UPDATE incident_analyses SET status=%s,inference_kind=%s,result=%s,model=%s,
                latency_ms=%s,input_tokens=%s,output_tokens=%s,provider_attempts=%s,error_code=%s,
                lease_until=NULL,finished_at=now()
            WHERE id=%s AND origin=%s AND status='running' AND attempts=%s AND lease_until>now()
            RETURNING id
        """,(outcome.status,outcome.kind,Jsonb(outcome.result) if outcome.result is not None else None,
             outcome.model,outcome.latency_ms,outcome.input_tokens,outcome.output_tokens,outcome.attempts,
             outcome.error,job["id"],job["origin"],job["attempts"])).fetchone()
        return result is not None
