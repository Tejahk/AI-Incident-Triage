"""Origin-scoped, bounded database operations and audited incident transitions."""
from typing import Literal, Annotated

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.telemetry.storage import pooled

Severity = Literal["low","medium","high","critical"]
SEVERITIES = {"low":1,"medium":2,"high":3,"critical":4}
Text = Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=1000)]
Assignee = Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=100)]


class Workflow(BaseModel):
    model_config=ConfigDict(extra="forbid")
    action: Literal["assign","start","resolve","reopen","set_severity"]
    assignee: Assignee | None = None
    resolution: Text | None = None
    severity: Severity | None = None

    @model_validator(mode="after")
    def relevant_fields(self):
        expected={"assign":{"assignee"},"start":set(),"resolve":{"resolution"},"reopen":set(),"set_severity":{"severity"}}[self.action]
        supplied={k for k in ("assignee","resolution","severity") if getattr(self,k) is not None}
        if expected!=supplied or any("\x00" in getattr(self,k) for k in supplied):
            raise ValueError("Invalid workflow fields")
        return self


class NotFound(Exception):
    pass


class InvalidTransition(Exception):
    pass


INCIDENT_COLUMNS="id,origin,correlation_key,rule,title,severity,status,assignee,resolution,created_at,updated_at,first_seen,last_seen,resolved_at"


def page(rows,limit):
    return {"items":rows[:limit],"next_cursor":rows[limit-1]["id"] if len(rows)>limit else None}


def label(row):
    row["severity"]=list(SEVERITIES)[row["severity"]-1]
    return row


def telemetry_page(cfg,origin,limit,before,kind,source,q,trace_id):
    filters=["origin=%s"]; params=[origin]
    for clause,value in (
        ("id<%s",before),("kind=%s",kind),("source=%s",source),
        ("strpos(lower(payload::text),lower(%s))>0",q),("telemetry_trace_key(payload)=%s",trace_id)):
        if value is not None:
            filters.append(clause); params.append(value)
    with pooled(cfg, namespace="operations") as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT id,origin,source,kind,observed_at,received_at,payload FROM telemetry_events WHERE "
                    +" AND ".join(filters)+" ORDER BY id DESC LIMIT %s",(*params,limit+1))
        return page(cur.fetchall(),limit)


def incident_page(cfg,origin,limit,before,status,severity):
    filters=["origin=%s"]; params=[origin]
    for clause,value in (("id<%s",before),("status=%s",status),("severity=%s",SEVERITIES.get(severity))):
        if value is not None:
            filters.append(clause); params.append(value)
    with pooled(cfg, namespace="operations") as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT "+INCIDENT_COLUMNS+" FROM incidents WHERE "+" AND ".join(filters)
                    +" ORDER BY id DESC LIMIT %s",(*params,limit+1))
        return page([label(row) for row in cur.fetchall()],limit)


def incident_detail(cfg,origin,incident_id):
    with pooled(cfg, namespace="operations") as conn, conn.cursor(row_factory=dict_row) as cur:
        row=cur.execute("SELECT "+INCIDENT_COLUMNS+" FROM incidents WHERE origin=%s AND id=%s",(origin,incident_id)).fetchone()
        if not row:
            raise NotFound
        counts=cur.execute("""
            SELECT count(*) AS evidence_count,
                count(DISTINCT coalesce(t.payload->'attributes'->>'service.name',t.source)) AS evidence_services
            FROM incident_timeline l JOIN telemetry_events t ON t.origin=l.origin AND t.id=l.event_pk
            WHERE l.origin=%s AND l.incident_id=%s
        """,(origin,incident_id)).fetchone()
        return {**label(row),**counts}


def timeline_page(cfg,origin,incident_id,limit,before,event_id=None):
    with pooled(cfg, namespace="operations") as conn, conn.cursor(row_factory=dict_row) as cur:
        if not cur.execute("SELECT id FROM incidents WHERE origin=%s AND id=%s",(origin,incident_id)).fetchone():
            raise NotFound
        # Use the existing incident/event index for exact citation lookup.
        filters = ["l.origin=%s", "l.incident_id=%s"]
        params = [origin, incident_id]
        for clause,value in (("l.id<%s",before),("l.event_pk=%s",event_id)):
            if value is not None:
                filters.append(clause)
                params.append(value)
        cur.execute("""
            SELECT l.id,l.action,l.actor,l.recorded_at,l.details,l.event_pk,
                t.source,t.kind,t.observed_at,t.payload
            FROM incident_timeline l LEFT JOIN telemetry_events t
              ON t.origin=l.origin AND t.id=l.event_pk
            WHERE """+" AND ".join(filters)+"""
            ORDER BY l.id DESC LIMIT %s
        """,(*params,limit+1))
        return page(cur.fetchall(),limit)


def workflow(cfg,origin,incident_id,change):
    with pooled(cfg, namespace="operations") as conn, conn.cursor(row_factory=dict_row) as cur:
        row=cur.execute("SELECT "+INCIDENT_COLUMNS+" FROM incidents WHERE origin=%s AND id=%s FOR UPDATE",(origin,incident_id)).fetchone()
        if not row:
            raise NotFound
        action=change.action
        status=row["status"]
        if action=="assign" and status!="resolved":
            sql="assignee=%s"; args=(change.assignee,); audit="assigned"; details={"from":row["assignee"],"to":change.assignee}
        elif action=="start" and status=="open" and row["assignee"]:
            sql="status='in_progress'"; args=(); audit="in_progress"; details={"from":status,"to":"in_progress"}
        elif action=="resolve" and status=="in_progress":
            sql="status='resolved',resolved_at=now(),resolution=%s"; args=(change.resolution,); audit="resolved"; details={"resolution":change.resolution}
        elif action=="reopen" and status=="resolved":
            sql="status='open',resolved_at=NULL,resolution=NULL"; args=(); audit="reopened"; details={"from":status,"to":"open"}
        elif action=="set_severity" and status!="resolved":
            sql="severity=%s"; args=(SEVERITIES[change.severity],); audit="severity_changed"; details={"from":list(SEVERITIES)[row["severity"]-1],"to":change.severity}
        else:
            raise InvalidTransition
        result=cur.execute("UPDATE incidents SET "+sql+",updated_at=now() WHERE origin=%s AND id=%s RETURNING "+INCIDENT_COLUMNS,(*args,origin,incident_id)).fetchone()
        cur.execute("""
            INSERT INTO incident_timeline(origin,incident_id,action,actor,details)
            VALUES (%s,%s,%s,%s,%s)
        """,(origin,incident_id,audit,"operator:"+origin,Jsonb(details)))
        return label(result)


def summary(cfg,origin):
    with pooled(cfg, namespace="operations") as conn, conn.cursor(row_factory=dict_row) as cur:
        counts=cur.execute("""
            SELECT count(*) FILTER (WHERE status='open') AS open,
                count(*) FILTER (WHERE status='in_progress') AS in_progress,
                count(*) FILTER (WHERE status='resolved') AS resolved,
                count(*) FILTER (WHERE severity=4 AND status<>'resolved') AS critical_active
            FROM incidents WHERE origin=%s
        """,(origin,)).fetchone()
        telemetry=cur.execute("""
            SELECT kind,count(*) AS count FROM telemetry_events
            WHERE origin=%s AND received_at>=now()-interval '24 hours' GROUP BY kind
        """,(origin,)).fetchall()
        detection=cur.execute("""
            SELECT count(*) FILTER (WHERE NOT j.dead) AS pending,
                count(*) FILTER (WHERE j.dead) AS dead
            FROM detection_jobs j JOIN telemetry_events t ON t.id=j.event_pk WHERE t.origin=%s
        """,(origin,)).fetchone()
        return {"origin":origin,"incidents":counts,"telemetry_last_24h":{r["kind"]:r["count"] for r in telemetry},"detection":detection}


def audit_history(cfg, origin, limit):
    """Latest bounded human/workflow/review actions; evidence is on the separate timeline."""
    with pooled(cfg, namespace="operations") as conn, conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute("""
            SELECT * FROM (
                (SELECT 'workflow-'||id AS id,incident_id,action,actor,recorded_at,details
                 FROM incident_timeline WHERE origin=%s AND event_pk IS NULL
                 ORDER BY recorded_at DESC,id DESC LIMIT %s)
                UNION ALL
                (SELECT 'review-'||id AS id,incident_id,'analysis_'||review_status AS action,
                    reviewer AS actor,reviewed_at AS recorded_at,
                    jsonb_build_object('analysis_id',id,'notes',review_notes) AS details
                 FROM incident_analyses WHERE origin=%s AND reviewed_at IS NOT NULL
                 ORDER BY reviewed_at DESC,id DESC LIMIT %s)
            ) audit ORDER BY recorded_at DESC,id DESC LIMIT %s
        """, (origin,limit,origin,limit,limit)).fetchall()
        return {"items": rows}
