"""Simulator admissions and lifecycle changes, always on the simulated origin."""
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, model_validator

from app.telemetry.models import Batch
from app.telemetry.queue import admission_rows, admit_rows, rate_admit, RateLimited
from app.telemetry.storage import pooled
from app.incidents.operations import NotFound, InvalidTransition

SCENARIOS = json.loads(Path(__file__).with_name("scenarios.json").read_text())
Scenario = Literal["db_timeout", "memory_pressure", "service_cascade"]
MAX_RUNS_PER_MINUTE = 6
MAX_CHANGES_PER_SECOND = 12
LOCK = 746812042


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["start", "replay", "reset"]
    scenario: Scenario | None = None
    request_id: UUID | None = None
    run_id: UUID | None = None

    @model_validator(mode="after")
    def fields(self):
        expected = {"start": {"scenario", "request_id"}, "replay": {"run_id", "request_id"},
                    "reset": {"run_id"}}[self.action]
        if {k for k in ("scenario", "request_id", "run_id") if getattr(self, k) is not None} != expected:
            raise ValueError("Invalid simulator change")
        if any(v is not None and v.int == 0 for v in (self.request_id, self.run_id)):
            raise ValueError("Invalid run identifier")
        return self


def make_batch(scenario, run_id, trace_id):
    now = datetime.now(timezone.utc).isoformat()
    data = []
    for template in SCENARIOS[scenario]["events"]:
        event = {**template, "event_id": str(uuid4()), "timestamp": now,
                 "attributes": {"service.name": template["source"], "trace_id": trace_id,
                                "simulation.run_id": str(run_id), "simulation.scenario": scenario}}
        if event["kind"] == "trace":
            event.update(trace_id=trace_id, span_id=uuid4().hex[:16])
        data.append(event)
    if not 1 <= len(data) <= 12:
        raise ValueError("Simulator fixture exceeds event budget")
    return Batch.model_validate({"events": data})


SELECT = """
SELECT r.id,r.scenario,r.trace_id,r.job_id,r.event_count,r.replay_of,r.created_at,r.reset_at,
       j.state AS job_state,i.id AS incident_id
FROM simulator_runs r
JOIN ingestion_jobs j ON j.id=r.job_id AND j.origin='simulated'
LEFT JOIN incidents i ON i.origin='simulated' AND i.correlation_key='trace:'||r.trace_id
"""


def find(cur, run_id):
    row = cur.execute(SELECT + " WHERE r.id=%s", (run_id,)).fetchone()
    if not row:
        raise NotFound
    return row


def list_runs(cfg):
    with pooled(cfg, namespace="operations") as conn, conn.cursor(row_factory=dict_row) as cur:
        return {"items": cur.execute(SELECT + " ORDER BY r.created_at DESC,r.id DESC LIMIT 20").fetchall()}


def change(cfg, command):
    # Charge all valid mutation attempts, including reset, retry and failed admission.
    # Release this limiter row before queue/incident operations.
    with pooled(cfg, namespace="operations") as conn:
        row = conn.execute("""
            INSERT INTO simulator_rate(singleton,window_start,requests)
            VALUES (true,date_trunc('second',clock_timestamp()),1)
            ON CONFLICT (singleton) DO UPDATE SET
                requests=CASE WHEN simulator_rate.window_start<excluded.window_start
                              THEN 1 ELSE simulator_rate.requests+1 END,
                window_start=greatest(simulator_rate.window_start,excluded.window_start)
            WHERE simulator_rate.window_start<excluded.window_start
               OR simulator_rate.requests<%s
            RETURNING requests
        """, (MAX_CHANGES_PER_SECOND,)).fetchone()
        if not row:
            raise RateLimited
    # One transaction: metadata, origin rate charge, capacity, job and identities.
    # No direct materialization or deletion, even on reset.
    with pooled(cfg, namespace="operations") as conn, conn.cursor(row_factory=dict_row) as cur:
        if not conn.execute("SELECT pg_try_advisory_xact_lock(%s)", (LOCK,)).fetchone()[0]:
            raise RateLimited
        if command.action == "reset":
            run = find(cur, command.run_id)
            if run["reset_at"] is None:
                cur.execute("UPDATE simulator_runs SET reset_at=now() WHERE id=%s", (command.run_id,))
            return find(cur, command.run_id)
        replay_of = command.run_id if command.action == "replay" else None
        scenario = find(cur, replay_of)["scenario"] if replay_of else command.scenario
        existing = cur.execute(SELECT + " WHERE r.id=%s", (command.request_id,)).fetchone()
        if existing:
            if existing["scenario"] != scenario or existing["replay_of"] != replay_of:
                raise InvalidTransition
            return existing
        recent = conn.execute("""
            SELECT count(*) FROM simulator_runs WHERE created_at >= now()-interval '1 minute'
        """).fetchone()[0]
        if recent >= MAX_RUNS_PER_MINUTE:
            raise RateLimited
        rate_admit(conn, cfg, "simulated")
        trace_id, job_id = uuid4().hex, uuid4()
        batch = make_batch(scenario, command.request_id, trace_id)
        result = admit_rows(conn, cfg, "simulated", admission_rows(batch), job_id)
        if result["queued"] != len(batch.events):
            raise InvalidTransition
        cur.execute("""
            INSERT INTO simulator_runs(id,scenario,trace_id,job_id,event_count,replay_of)
            VALUES (%s,%s,%s,%s,%s,%s)
        """, (command.request_id, scenario, trace_id, job_id, len(batch.events), replay_of))
        return find(cur, command.request_id)
