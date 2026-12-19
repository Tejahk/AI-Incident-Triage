"""Small, loopback-only measured smoke. Not a k6 benchmark or capacity proof."""
import concurrent.futures
import json
import os
import statistics
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from uuid import uuid4

TOKEN = os.environ["TELEMETRY_SIMULATED_TOKEN"]
SOURCE = "smoke-" + uuid4().hex
BASES = ("http://127.0.0.1:18000", "http://127.0.0.1:18001")


def send(i):
    start = time.perf_counter()
    body = json.dumps({"events": [{"kind":"log","event_id":str(uuid4()),
        "timestamp":datetime.now(timezone.utc).isoformat(),"source":SOURCE,
        "severity":"INFO","message":"Simulated local smoke"}]}).encode()
    req = urllib.request.Request(BASES[i%len(BASES)]+"/api/telemetry/ingest/async",data=body,
        headers={"Authorization":"Bearer "+TOKEN,"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=10) as res:
            data=json.load(res)
            assert data["origin"]=="simulated" and data["queued"]==1
            status=res.status
    except urllib.error.HTTPError as exc:
        status=exc.code
    return status,(time.perf_counter()-start)*1000


def main():
    for base in BASES:
        req=urllib.request.Request(base+"/api/telemetry/monitor", headers={"Authorization":"Bearer "+TOKEN})
        with urllib.request.urlopen(req,timeout=5) as res:
            if json.load(res)["origin"] != "simulated":
                raise RuntimeError("Simulated credential required")
    count=200
    start=time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(send,range(count)))
    elapsed=time.perf_counter()-start
    statuses=Counter(status for status,_ in results)
    latencies=[latency for _,latency in results]
    print(json.dumps({"source":SOURCE,"requests":count,"statuses":statuses,"seconds":elapsed,
        "requests_per_second":count/elapsed,"p50_ms":statistics.median(latencies),
        "p95_ms":statistics.quantiles(latencies,n=100,method="inclusive")[94]}),flush=True)
    if statuses != {202:count}:
        raise SystemExit(1)


if __name__=="__main__":
    main()
