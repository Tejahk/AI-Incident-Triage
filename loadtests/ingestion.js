import http from 'k6/http';
import { check } from 'k6';
import exec from 'k6/execution';
import crypto from 'k6/crypto';
import { Counter, Rate } from 'k6/metrics';

const profiles = {
  smoke: { rate: 10, seconds: 10, pre: 5, max: 20 },
  small: { rate: 100, seconds: 10, pre: 30, max: 100 },
  medium: { rate: 500, seconds: 20, pre: 100, max: 500 },
  large: { rate: 1000, seconds: 50, pre: 200, max: 1000 },
  burst500k: { rate: 10000, seconds: 50, pre: 1000, max: 5000 },
};
const profile = __ENV.PROFILE || 'smoke';
const p = profiles[profile];
const ciAudit = __ENV.CI_ACK_IDS === '1';
const base = (__ENV.TARGET || 'http://127.0.0.1:8080').replace(/\/$/, '');
const local = /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(base);
if (!p) throw new Error('Unknown profile');
if (ciAudit && (!local || !['smoke', 'small', 'medium'].includes(profile))) {
  throw new Error('CI audit mode requires a local bounded profile');
}
if ((!local || profile !== 'smoke') && __ENV.CONFIRM_AUTHORIZED !== 'YES') {
  throw new Error('Explicit authorization and sufficient capacity required');
}
if (!local && !/^https:\/\/[a-zA-Z0-9.-]+(:\d+)?$/.test(base)) {
  throw new Error('Remote target must be a trusted HTTPS origin');
}
if (!__ENV.TELEMETRY_SIMULATED_TOKEN || __ENV.TELEMETRY_SIMULATED_TOKEN.length < 32) {
  throw new Error('Set the simulated credential in the environment');
}
if (!/^[A-Za-z0-9_-]{1,40}$/.test(__ENV.RUN_ID || '')) throw new Error('Set a unique RUN_ID');
const targetRequests = p.rate * p.seconds;
// Keep scheduler invocations separate from actual ingestion submissions.
const sent = new Counter('ingest_sent');
const boundarySkips = new Counter('ingest_scheduler_boundary_skips');
const accepted = new Counter('ingest_acknowledged');
const queued = new Counter('ingest_new_events');
const duplicates = new Counter('ingest_duplicate_events');
const rejected = new Counter('ingest_overload');
const unexpected = new Counter('ingest_unexpected');
const reasons = ['rate_limit', 'inflight_limit', 'pool_timeout', 'pool_wait_limit',
  'queue_capacity', 'db_lock_timeout', 'db_deadlock', 'db_statement_timeout',
  'db_unavailable', 'db_error', 'storage_encoding', 'upstream_or_unclassified'];
const reasonCounters = Object.fromEntries(reasons.map(r => [r, new Counter('ingest_reject_' + r)]));
const acceptRate = new Rate('ingest_acceptance');
const params = { headers: { Authorization: 'Bearer ' + __ENV.TELEMETRY_SIMULATED_TOKEN,
  'Content-Type': 'application/json' }, redirects: 0, timeout: '10s' };
export const options = {
  scenarios: { ingestion: { executor: 'constant-arrival-rate', rate: p.rate,
    timeUnit: '1s', duration: p.seconds + 's', preAllocatedVUs: p.pre, maxVUs: p.max,
    gracefulStop: '20s' } },
  thresholds: {
    dropped_iterations: ['count==0'],
    ingest_acceptance: ['rate>0.99'], ingest_unexpected: ['count==0'],
    'http_req_duration{operation:ingest}': ['p(95)<' + (__ENV.P95_MS || '500')],
    ...(ciAudit ? {
      ingest_sent: ['count==' + targetRequests],
      ingest_scheduler_boundary_skips: ['count<=1'],
      'http_reqs{operation:ingest}': ['count==' + targetRequests],
    } : {}),
  },
  discardResponseBodies: false,
};
export function setup() {
  const res = http.get(base + '/api/telemetry/monitor', {...params, tags:{operation:'monitor'}});
  if (res.status !== 200 || res.json().origin !== 'simulated') throw new Error('Simulated credential required; preflight failed');
  console.log(JSON.stringify({profile, target_requests: targetRequests, source:'load-'+__ENV.RUN_ID,
    before:res.json()}));
  for (const name of reasons) reasonCounters[name].add(0);
  if (ciAudit) { sent.add(0); boundarySkips.add(0); }
  return { timestamp: new Date().toISOString() };
}
export default function(data) {
  const index = exec.scenario.iterationInTest;
  // k6 v1.0.0 may select one final arrival timer at the duration boundary.
  // Do not submit anything at or beyond the strict CI request budget.
  if (ciAudit && index >= targetRequests) {
    boundarySkips.add(1);
    return;
  }
  const hex = crypto.sha256(__ENV.RUN_ID + ':' + index, 'hex').slice(0,32);
  const id = hex.slice(0,8)+'-'+hex.slice(8,12)+'-'+hex.slice(12,16)+'-'+hex.slice(16,20)+'-'+hex.slice(20);
  const body = JSON.stringify({events:[{kind:'log',event_id:id,timestamp:data.timestamp,
    source:'load-'+__ENV.RUN_ID,severity:'INFO',message:'Simulated load test event'}]});
  if (ciAudit) sent.add(1);
  const res = http.post(base+'/api/telemetry/ingest/async',body,{...params,tags:{operation:'ingest'}});
  let valid = false;
  if (res.status === 202) {
    try {
      const r = res.json();
      valid = r.origin==='simulated' && r.queued+r.duplicates===1;
      if (valid) {
        accepted.add(1); queued.add(r.queued); duplicates.add(r.duplicates);
        if (ciAudit) console.log('BENCH_ACK_ID=' + id);
      }
    } catch (_) { /* invalid receipt is unexpected */ }
  }
  if (res.status===429 || res.status===503) {
    rejected.add(1);
    const reason = res.headers['X-Ingest-Rejection'];
    reasonCounters[reasons.includes(reason) ? reason : 'upstream_or_unclassified'].add(1);
  }
  else if (!valid) unexpected.add(1);
  unexpected.add(0); rejected.add(0); accepted.add(0); queued.add(0); duplicates.add(0);
  acceptRate.add(valid);
  check(res, {'durably acknowledged':()=>valid});
}
export function teardown() {
  const res = http.get(base+'/api/telemetry/monitor',{...params,tags:{operation:'monitor'}});
  console.log(JSON.stringify({after:res.status===200?res.json():{status:res.status},
    note:'Reconcile accepted IDs in PostgreSQL after workers drain; no capacity claim from HTTP alone.'}));
}
