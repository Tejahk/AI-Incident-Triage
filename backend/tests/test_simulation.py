import os
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from app.analysis.evidence import snapshot, sufficient
from app.core.config import get_settings
from app.incidents.detection import process_detection, signal
from app.main import create_app
from app.migrations.__main__ import migrate
from app.simulation.service import SCENARIOS, make_batch
from app.telemetry.queue import process_batch
from app.telemetry.storage import connect
from test_incidents import cfg, OPS_REAL, OPS_SIM
from test_telemetry import REAL, SIM


def bearer(token):
    return {"Authorization": "Bearer " + token}


class SimulatorTests(unittest.TestCase):
    def test_bounded_templates_and_memory_signal(self):
        for name in SCENARIOS:
            trace, run = uuid4().hex, uuid4()
            batch = make_batch(name, run, trace)
            self.assertEqual(len(batch.events), 7)
            self.assertEqual({e.kind for e in batch.events}, {"log","metric","trace"})
            self.assertEqual(len({e.event_id for e in batch.events}), 7)
            self.assertTrue(all(e.attributes["trace_id"] == trace and
                                e.attributes["simulation.run_id"] == str(run) for e in batch.events))
            data = snapshot([{"event_pk": i+1,"source": e.source,"kind": e.kind,
                              "payload": e.model_dump(mode="json")} for i,e in enumerate(batch.events)])
            self.assertTrue(sufficient(data), name)
        self.assertEqual(signal({"kind":"metric","name":"memory.used","unit":"percent","value":96})[0],"memory_pressure")

    def test_forbidden_scopes_and_payloads_do_not_admit(self):
        app = create_app()
        app.dependency_overrides[get_settings] = cfg
        with TestClient(app) as client:
            body = {"action":"start","scenario":"db_timeout","request_id":str(uuid4())}
            for token,code in ((OPS_REAL,403),(REAL,401),(SIM,401),("invalid",401)):
                self.assertEqual(client.post("/api/ops/simulate",headers=bearer(token),json=body).status_code,code)
                self.assertEqual(client.get("/api/ops/simulations",headers=bearer(token)).status_code,code)
            for invalid in ({**body,"origin":"real"}, {**body,"scenario":"custom"}, {**body,"events":[]},
                            {"action":"reset","run_id":str(uuid4()),"request_id":str(uuid4())}):
                self.assertEqual(client.post("/api/ops/simulate",headers=bearer(OPS_SIM),json=invalid).status_code,422)
            self.assertEqual(client.post("/api/ops/simulate",headers={**bearer(OPS_SIM),"Content-Type":"application/json"},
                                         content=b"x"*2049).status_code,413)


@unittest.skipUnless(os.getenv("RUN_DB_INTEGRATION") == "1", "requires disposable PostgreSQL")
class SimulatorIntegration(unittest.TestCase):
    def test_admission_replay_reset_scope_and_rate_budget(self):
        settings = cfg()
        migrate(settings)
        app = create_app()
        app.dependency_overrides[get_settings] = cfg
        ids = []
        traces = []

        def cleanup():
            with connect(settings) as conn:
                # Only this test's isolated simulator runs.
                rows = conn.execute("SELECT id,job_id,trace_id FROM simulator_runs WHERE id=ANY(%s)",(ids,)).fetchall()
                jobs = [row[1] for row in rows]
                keys = ["trace:"+row[2] for row in rows]
                conn.execute("DELETE FROM simulator_runs WHERE id=ANY(%s)",(ids,))
                conn.execute("DELETE FROM incident_analyses WHERE incident_id IN (SELECT id FROM incidents WHERE origin='simulated' AND correlation_key=ANY(%s))",(keys,))
                conn.execute("DELETE FROM incident_timeline WHERE incident_id IN (SELECT id FROM incidents WHERE origin='simulated' AND correlation_key=ANY(%s))",(keys,))
                conn.execute("DELETE FROM incidents WHERE origin='simulated' AND correlation_key=ANY(%s)",(keys,))
                conn.execute("DELETE FROM detection_jobs WHERE event_pk IN (SELECT id FROM telemetry_events WHERE origin='simulated' AND telemetry_trace_key(payload)=ANY(%s))",(traces,))
                conn.execute("DELETE FROM telemetry_events WHERE origin='simulated' AND telemetry_trace_key(payload)=ANY(%s)",(traces,))
                conn.execute("DELETE FROM telemetry_identities WHERE origin='simulated' AND job_id=ANY(%s)",(jobs,))
                for job in jobs:
                    row=conn.execute("DELETE FROM ingestion_jobs WHERE id=%s RETURNING state,event_count,byte_count",(job,)).fetchone()
                    if row and row[0]!="completed":
                        conn.execute("UPDATE ingestion_capacity SET jobs=jobs-1,events=events-%s,bytes=bytes-%s WHERE singleton",row[1:])
        self.addCleanup(cleanup)
        with TestClient(app) as client:
            def post(body, expected=202):
                res=client.post("/api/ops/simulate",json=body,headers=bearer(OPS_SIM))
                self.assertEqual(res.status_code,expected,res.text)
                return res.json()
            with connect(settings) as conn:
                real_before=conn.execute("SELECT count(*) FROM telemetry_events WHERE origin='real'").fetchone()[0]
            request_id=uuid4(); ids.append(request_id)
            body={"action":"start","scenario":"db_timeout","request_id":str(request_id)}
            first=post(body); traces.append(first["trace_id"])
            self.assertEqual(post(body)["job_id"],first["job_id"])
            post({**body,"scenario":"memory_pressure"},409)
            for _ in range(40):
                if not process_batch(settings): break
            for _ in range(100):
                if not process_detection(settings): break
            runs=client.get("/api/ops/simulations",headers=bearer(OPS_SIM)).json()["items"]
            run=next(r for r in runs if r["id"]==str(request_id))
            self.assertEqual(run["job_state"],"completed")
            ident=run["incident_id"]; self.assertIsNotNone(ident)
            detail=client.get(f"/api/ops/incidents/{ident}",headers=bearer(OPS_SIM)).json()
            self.assertEqual(detail["evidence_count"],7)
            self.assertEqual(client.get(f"/api/ops/incidents/{ident}",headers=bearer(OPS_REAL)).status_code,404)
            client.post(f"/api/ops/incidents/{ident}/workflow",headers=bearer(OPS_SIM),json={"action":"assign","assignee":"Fixture"})
            actions=client.get("/api/ops/audit",headers=bearer(OPS_SIM)).json()["items"]
            self.assertTrue(any(r["incident_id"]==ident and r["action"]=="assigned" for r in actions))
            self.assertFalse(any(r["incident_id"]==ident for r in client.get("/api/ops/audit",headers=bearer(OPS_REAL)).json()["items"]))
            reset=post({"action":"reset","run_id":str(request_id)},200)
            self.assertIsNotNone(reset["reset_at"])
            self.assertEqual(post({"action":"reset","run_id":str(request_id)},200)["reset_at"],reset["reset_at"])
            self.assertEqual(client.get(f"/api/ops/incidents/{ident}",headers=bearer(OPS_SIM)).json()["evidence_count"],7)
            rid=uuid4(); ids.append(rid)
            replay=post({"action":"replay","run_id":str(request_id),"request_id":str(rid)})
            traces.append(replay["trace_id"]); self.assertNotEqual(replay["trace_id"],first["trace_id"])
            # Bounded distributed admission and rollback on capacity denial.
            app.dependency_overrides[get_settings] = lambda: cfg().model_copy(update={"queue_max_jobs":1})
            post({"action":"start","scenario":"memory_pressure","request_id":str(uuid4())},503)
            app.dependency_overrides[get_settings]=cfg
            for name in ("memory_pressure","service_cascade","db_timeout","memory_pressure"):
                rid=uuid4(); ids.append(rid)
                run=post({"action":"start","scenario":name,"request_id":str(rid)})
                traces.append(run["trace_id"])
            post({"action":"start","scenario":"service_cascade","request_id":str(uuid4())},429)
            with connect(settings) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM telemetry_events WHERE origin='real'").fetchone()[0],real_before)
                self.assertEqual(conn.execute("SELECT count(*) FROM simulator_runs WHERE id=ANY(%s)",(ids,)).fetchone()[0],6)
