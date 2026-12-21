import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.incidents.detection import process_detection, signal
from app.incidents.operations import Workflow
from app.main import create_app
from app.migrations.__main__ import migrate
from app.telemetry.storage import connect
from app.telemetry.queue import process_one
from test_telemetry import event, REAL, SIM, URL

OPS_REAL = "o" * 40
OPS_SIM = "p" * 40


def cfg():
    return Settings(telemetry_real_token=REAL, telemetry_simulated_token=SIM,
                    ops_real_token=OPS_REAL, ops_simulated_token=OPS_SIM)


class IncidentAuthTests(unittest.TestCase):
    def test_credentials_and_validation(self):
        app = create_app()
        app.dependency_overrides[get_settings] = cfg
        with TestClient(app) as client:
            for token in ("", REAL, SIM, "wrong"):
                self.assertEqual(client.get("/api/ops/session", headers={"Authorization": f"Bearer {token}"}).status_code, 401)
            for token, origin in ((OPS_REAL, "real"), (OPS_SIM, "simulated")):
                result = client.get("/api/ops/session", headers={"Authorization": f"Bearer {token}"})
                self.assertEqual(result.json(), {"origin": origin})
                self.assertEqual(result.headers["cache-control"], "no-store")
            self.assertEqual(client.get("/api/ops/telemetry?limit=101", headers={"Authorization": f"Bearer {OPS_REAL}"}).status_code, 422)
            app.dependency_overrides[get_settings] = lambda: cfg().model_copy(update={"ops_real_token": cfg().telemetry_real_token})
            self.assertEqual(client.get("/api/ops/session", headers={"Authorization": f"Bearer {REAL}"}).status_code, 401)
        for body in ({"action":"resolve"}, {"action":"start","assignee":"abc"}, {"action":"assign","assignee":"\x00"}):
            with self.assertRaises(ValidationError):
                Workflow.model_validate(body)

    def test_citation_lookup_auth_and_input_validation(self):
        app = create_app()
        app.dependency_overrides[get_settings] = cfg
        with TestClient(app) as client:
            path = "/api/ops/incidents/1/timeline?limit=1&event_id="
            for token in ("", REAL, SIM, "wrong"):
                self.assertEqual(client.get(path+"8", headers={"Authorization": f"Bearer {token}"}).status_code, 401)
            for invalid in ("0", "-1", "9223372036854775808", "not-an-id"):
                self.assertEqual(client.get(path+invalid, headers={"Authorization": f"Bearer {OPS_REAL}"}).status_code, 422)

    def test_rule_boundaries(self):
        self.assertIsNone(signal({"kind":"metric","name":"disk.used","unit":"percent","value":89.9}))
        self.assertEqual(signal({"kind":"metric","name":"disk.used","unit":"percent","value":90})[2], 3)
        self.assertIsNone(signal({"kind":"metric","name":"disk.used","unit":"bytes","value":100}))
        self.assertEqual(signal({"kind":"trace","status":"ok","duration_ms":1000})[2], 2)
        self.assertEqual(signal({"kind":"log","severity":"FATAL"})[2], 4)


@unittest.skipUnless(os.getenv("RUN_DB_INTEGRATION") == "1", "requires real PostgreSQL")
class IncidentIntegrationTests(unittest.TestCase):
    def test_origin_scoped_detection_workflow_and_dead_job(self):
        settings = cfg()
        migrate(settings)
        app = create_app()
        app.dependency_overrides[get_settings] = cfg
        source = "incident-test-" + uuid4().hex
        trace = uuid4().hex
        sources = (source, source+"-downstream")
        def clean():
            with connect(settings) as conn:
                conn.execute("DELETE FROM incident_timeline WHERE incident_id IN (SELECT id FROM incidents WHERE correlation_key=%s OR correlation_key LIKE %s)",("trace:"+trace,"%:"+source+":%"))
                conn.execute("DELETE FROM incidents WHERE correlation_key=%s OR correlation_key LIKE %s",("trace:"+trace,"%:"+source+":%"))
                conn.execute("DELETE FROM detection_jobs WHERE event_pk IN (SELECT id FROM telemetry_events WHERE source=ANY(%s))",(list(sources),))
                conn.execute("DELETE FROM telemetry_events WHERE source=ANY(%s)",(list(sources),))
                jobs=conn.execute("SELECT DISTINCT job_id FROM telemetry_identities WHERE source=ANY(%s) AND job_id IS NOT NULL",(list(sources),)).fetchall()
                conn.execute("DELETE FROM telemetry_identities WHERE source=ANY(%s)",(list(sources),))
                for (job,) in jobs:
                    row=conn.execute("DELETE FROM ingestion_jobs WHERE id=%s RETURNING state,event_count,byte_count",(job,)).fetchone()
                    if row and row[0] != "completed":
                        conn.execute("UPDATE ingestion_capacity SET jobs=jobs-1,events=events-%s,bytes=bytes-%s WHERE singleton",row[1:])
        self.addCleanup(clean)
        with TestClient(app) as client:
            def ingest(record, token=REAL):
                result = client.post(URL,json={"events":[record]},headers={"Authorization":f"Bearer {token}"})
                self.assertEqual(result.status_code,200,result.text)
            def get(path, token=OPS_REAL):
                return client.get("/api/ops"+path,headers={"Authorization":f"Bearer {token}"})
            def change(ident, body, token=OPS_REAL):
                return client.post(f"/api/ops/incidents/{ident}/workflow",json=body,headers={"Authorization":f"Bearer {token}"})
            def drain():
                for _ in range(100):
                    if not process_detection(settings):
                        return
                self.fail("Detector did not drain")
            ingest(event("trace",source=source,trace_id=trace))
            drain()
            queued = client.post(URL+"/async",json={"events":[event(source=sources[1],severity="error",attributes={"trace_id":trace})]},headers={"Authorization":f"Bearer {REAL}"})
            self.assertEqual(queued.status_code,202)
            self.assertEqual(get("/incidents").json()["items"],[])
            self.assertTrue(process_one(settings))
            ingest(event(source=source,severity="fatal",attributes={"trace_id":trace}),SIM)
            drain()
            real = get("/incidents").json()["items"][0]
            simulated = get("/incidents",OPS_SIM).json()["items"][0]
            ident = real["id"]
            self.assertNotEqual(ident,simulated["id"])
            self.assertEqual(real["severity"],"high")
            self.assertEqual(simulated["severity"],"critical")
            detail = get(f"/incidents/{ident}").json()
            self.assertEqual((detail["evidence_count"],detail["evidence_services"]),(2,2))
            self.assertEqual(get(f"/incidents/{ident}",OPS_SIM).status_code,404)
            self.assertEqual(get(f"/incidents/{ident}/timeline",OPS_SIM).status_code,404)
            self.assertEqual(change(ident,{"action":"assign","assignee":"operator"},OPS_SIM).status_code,404)
            page = get("/telemetry?limit=1&trace_id="+trace).json()
            self.assertEqual(len(page["items"]),1)
            second = get(f"/telemetry?limit=1&trace_id={trace}&before={page['next_cursor']}").json()
            self.assertEqual(len(second["items"]),1)
            self.assertNotEqual(page["items"][0]["id"],second["items"][0]["id"])
            self.assertIsNone(second["next_cursor"])
            self.assertEqual(get("/telemetry?trace_id="+trace,OPS_SIM).json()["items"][0]["origin"],"simulated")
            self.assertEqual(change(ident,{"action":"resolve","resolution":"fixed"}).status_code,409)
            for body in ({"action":"assign","assignee":"operator"},{"action":"start"},{"action":"set_severity","severity":"critical"},{"action":"resolve","resolution":"fixed"},{"action":"reopen"}):
                self.assertEqual(change(ident,body).status_code,200)
            entries = get(f"/incidents/{ident}/timeline?limit=100").json()["items"]
            self.assertEqual(len(entries),7)
            self.assertEqual(sum(entry["event_pk"] is not None for entry in entries),2)
            self.assertEqual(get(f"/incidents/{ident}").json()["status"],"open")
            # An older evidence event must be retrievable even when the newest
            # timeline page contains only workflow actions. Filter by event_pk,
            # not the independent timeline row ID.
            oldest = next(entry for entry in reversed(entries) if entry["event_pk"] is not None)
            event_id = oldest["event_pk"]
            timeline = f"/incidents/{ident}/timeline?limit=1"
            self.assertIsNone(get(timeline).json()["items"][0]["event_pk"])
            exact = get(timeline+f"&event_id={event_id}")
            self.assertEqual(exact.status_code,200)
            self.assertEqual(exact.json(),{"items":[oldest],"next_cursor":None})
            self.assertEqual(exact.headers["cache-control"],"no-store")
            self.assertEqual(get(timeline+f"&event_id={event_id}",OPS_SIM).status_code,404)
            sim_entries = get(f"/incidents/{simulated['id']}/timeline",OPS_SIM).json()["items"]
            self.assertEqual(get(timeline+f"&event_id={sim_entries[0]['event_pk']}").json()["items"],[])
            self.assertEqual(get(timeline+"&event_id=9223372036854775807").json()["items"],[])
            with connect(settings) as conn:
                unrelated = conn.execute("""
                    INSERT INTO incidents(origin,correlation_key,rule,title,severity,first_seen,last_seen)
                    VALUES ('real',%s,'test','Unrelated incident',2,now(),now()) RETURNING id
                """,("test:"+source+":unrelated",)).fetchone()[0]
            self.assertEqual(get(f"/incidents/{unrelated}/timeline?event_id={event_id}").json()["items"],[])
            ingest(event(source=source,severity="error"))
            with connect(settings) as conn:
                pk=conn.execute("SELECT max(id) FROM telemetry_events WHERE source=%s",(source,)).fetchone()[0]
                conn.execute("UPDATE detection_jobs SET attempts=4 WHERE event_pk=%s",(pk,))
            with patch("app.incidents.detection.correlate",side_effect=RuntimeError("test failure")):
                self.assertTrue(process_detection(settings))
            with connect(settings) as conn:
                self.assertEqual(conn.execute("SELECT dead,attempts FROM detection_jobs WHERE event_pk=%s",(pk,)).fetchone(),(True,5))
                self.assertTrue(conn.execute("SELECT 1 FROM telemetry_events WHERE id=%s",(pk,)).fetchone())
            self.assertEqual(get("/summary").json()["detection"]["dead"],1)
