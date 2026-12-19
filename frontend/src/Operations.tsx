import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { ChevronRight, LogOut, RefreshCw, Search } from 'lucide-react';

type Origin = 'real' | 'simulated';
type View = 'incidents' | 'telemetry';
type Page<T> = { items: T[]; next_cursor: number | null };
type Incident = { id: number; title: string; rule: string; severity: string; status: string; assignee: string | null; resolution: string | null; last_seen: string; evidence_count?: number; evidence_services?: number };
type Event = { id: number; source: string; kind: string; observed_at: string; payload: unknown };
type Timeline = { id: number; action: string; actor: string; recorded_at: string; details: unknown; event_pk: number | null; source: string | null; kind: string | null; observed_at: string | null; payload: unknown };
type Summary = { incidents: { open: number; in_progress: number; resolved: number; critical_active: number }; telemetry_last_24h: Record<string, number>; detection: { pending: number; dead: number } };

function useData<T>(token: string, path: string | null, revision: number) {
  const [state, setState] = useState<{ data?: T; error?: string; key: string }>({ key: '' });
  const key = path + ':' + revision;
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort(), 10000);
    request<T>(token, path, { signal: controller.signal }).then(data => {
      if (active) setState({ data, key });
    }).catch(error => {
      if (active) setState({ error: error instanceof Error ? error.message : 'Request failed', key });
    }).finally(() => window.clearTimeout(timeout));
    return () => { active = false; controller.abort(); window.clearTimeout(timeout); };
  }, [token, path, revision, key]);
  return state.key === key ? state : { key };
}

async function request<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch('/api/ops' + path, { ...init, cache: 'no-store', headers: { Authorization: 'Bearer ' + token, ...(init.body ? { 'Content-Type': 'application/json' } : {}) } });
  if (!response.ok) throw new Error(response.status === 401 ? 'Invalid operator credential. Sign out and try again.' : response.status === 409 ? 'Incident state changed. Refresh and retry.' : 'Request failed (' + response.status + ').');
  return response.json() as Promise<T>;
}
const time = (value: string) => new Date(value).toLocaleString();
const status = (value: string) => value.replaceAll('_', ' ');
const severities = ['low', 'medium', 'high', 'critical'];

function Pager({ cursor, next, onChange }: { cursor: number | null; next?: number | null; onChange: (value: number | null) => void }) {
  return <div className="pager"><button className="secondary" disabled={cursor === null} onClick={() => onChange(null)}>First page</button><button disabled={next == null} onClick={() => onChange(next ?? null)}>Next page <ChevronRight size={15} aria-hidden="true" /></button></div>;
}

function Detail({ token, id, revision, refresh, close }: { token: string; id: number; revision: number; refresh: () => void; close: () => void }) {
  const detail = useData<Incident>(token, '/incidents/' + id, revision);
  const [cursor, setCursor] = useState<number | null>(null);
  const timeline = useData<Page<Timeline>>(token, '/incidents/' + id + '/timeline?limit=25' + (cursor ? '&before=' + cursor : ''), revision);
  const [assignee, setAssignee] = useState('');
  const [resolution, setResolution] = useState('');
  const [severity, setSeverity] = useState('high');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function change(action: string, fields: Record<string, string> = {}) {
    setBusy(true); setError('');
    try {
      await request(token, '/incidents/' + id + '/workflow', { method: 'POST', body: JSON.stringify({ action, ...fields }), signal: AbortSignal.timeout(10000) });
      setCursor(null); refresh();
    } catch (e) { setError(e instanceof Error ? e.message : 'Workflow failed'); }
    finally { setBusy(false); }
  }
  const item = detail.data;
  return <section className="panel detail" aria-label="Incident detail"><div className="panel-heading"><h2>Incident #{id}</h2><button className="secondary" onClick={close}>Close</button></div>
    {detail.error ? <p className="notice" role="alert">{detail.error}</p> : !item ? <p className="notice" role="status">Loading incident…</p> : <div className="detail-body">
      <h3>{item.title}</h3><div className="detail-meta"><span className={'severity ' + item.severity}>{item.severity}</span><span>{status(item.status)}</span><span>Assignee: {item.assignee || 'Unassigned'}</span><span>{item.evidence_count} evidence records · {item.evidence_services} services</span></div>
      {item.resolution && <p>Resolution: {item.resolution}</p>}
      <div className="workflow">
        {item.status !== 'resolved' && <>
          <form onSubmit={e => { e.preventDefault(); void change('assign', { assignee }); }}><label>Assignee<input required maxLength={100} value={assignee} onChange={e => setAssignee(e.target.value)} /></label><button disabled={busy}>Assign</button></form>
          <form onSubmit={e => { e.preventDefault(); void change('set_severity', { severity }); }}><label>Severity<select value={severity} onChange={e => setSeverity(e.target.value)}>{severities.map(s => <option key={s}>{s}</option>)}</select></label><button disabled={busy}>Set severity</button></form>
        </>}
        {item.status === 'open' && <button disabled={busy || !item.assignee} onClick={() => void change('start')}>Start investigation</button>}
        {item.status === 'in_progress' && <form onSubmit={e => { e.preventDefault(); void change('resolve', { resolution }); }}><label>Resolution notes<textarea required maxLength={1000} value={resolution} onChange={e => setResolution(e.target.value)} /></label><button disabled={busy}>Resolve incident</button></form>}
        {item.status === 'resolved' && <button disabled={busy} onClick={() => void change('reopen')}>Reopen incident</button>}
      </div>{error && <p role="alert" className="notice">{error}</p>}
      <h3>Evidence and activity timeline</h3>
      {timeline.error ? <p role="alert">{timeline.error}</p> : !timeline.data ? <p role="status">Loading timeline…</p> : <ol className="timeline">{timeline.data.items.map(entry => <li key={entry.id}><strong>{status(entry.action)}</strong><small>{time(entry.recorded_at)} · {entry.actor}</small>{entry.event_pk ? <><p>Event #{entry.event_pk} · {entry.source} · {entry.kind} · {entry.observed_at && time(entry.observed_at)}</p><details><summary>Telemetry evidence</summary><pre>{JSON.stringify(entry.payload, null, 2)}</pre></details></> : <pre>{JSON.stringify(entry.details, null, 2)}</pre>}</li>)}</ol>}
      <Pager cursor={cursor} next={timeline.data?.next_cursor} onChange={setCursor} />
    </div>}
  </section>;
}

function Dashboard({ token, origin, view, signOut }: { token: string; origin: Origin; view: View; signOut: () => void }) {
  const [revision, setRevision] = useState(0);
  const [cursor, setCursor] = useState<number | null>(null);
  const [filters, setFilters] = useState('');
  const [selected, setSelected] = useState<number | null>(null);
  const summary = useData<Summary>(token, '/summary', revision);
  const result = useData<Page<Incident | Event>>(token, '/' + view + '?limit=25' + filters + (cursor ? '&before=' + cursor : ''), revision);
  const refresh = () => setRevision(x => x + 1);
  function search(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); const params = new URLSearchParams();
    for (const [k, v] of new FormData(e.currentTarget)) if (typeof v === 'string' && v.trim()) params.set(k, v.trim());
    setCursor(null); setSelected(null); setFilters(params.size ? '&' + params.toString() : ''); refresh();
  }
  const counts = summary.data;
  return <>
    <div className="page-heading"><div><h1>{view === 'incidents' ? 'Incident operations' : 'Telemetry search'}</h1><p>Database records · {origin === 'real' ? 'Real telemetry only' : 'Simulated telemetry only'}</p></div><div className="actions"><button className="secondary" onClick={refresh}><RefreshCw size={15} aria-hidden="true" /> Refresh</button><button className="secondary" onClick={signOut}><LogOut size={15} aria-hidden="true" /> Sign out</button></div></div>
    <div className={'origin-banner ' + origin}><strong>{origin === 'real' ? 'REAL DATA' : 'SIMULATED DATA'}</strong> {origin === 'real' ? 'Collector-authenticated origin' : 'Test and load-generated records'}</div>
    {summary.error ? <p className="notice" role="alert">{summary.error}</p> : !counts ? <p role="status">Loading database summary…</p> : <><div className="metrics">{([['Open incidents', counts.incidents.open], ['Investigating', counts.incidents.in_progress], ['Critical active', counts.incidents.critical_active], ['Resolved', counts.incidents.resolved]] as const).map(([label, value]) => <div className="metric" key={label}><span>{label}</span><strong>{value.toLocaleString()}</strong></div>)}</div><p className="scope-note">Detection jobs: {counts.detection.pending} pending, {counts.detection.dead} dead · Last 24 hours: {counts.telemetry_last_24h.log ?? 0} logs, {counts.telemetry_last_24h.metric ?? 0} metrics, {counts.telemetry_last_24h.trace ?? 0} traces</p></>}
    <section className="panel records"><div className="panel-heading"><h2>{view === 'incidents' ? 'Incident register' : 'Telemetry records'}</h2><span>Newest first</span></div>
      <form className="filters" onSubmit={search}>
        {view === 'incidents' ? <><label>Status<select name="status"><option value="">All statuses</option><option value="open">Open</option><option value="in_progress">In progress</option><option value="resolved">Resolved</option></select></label><label>Severity<select name="severity"><option value="">All severities</option>{severities.map(s => <option key={s}>{s}</option>)}</select></label></> : <><label>Kind<select name="kind"><option value="">All kinds</option><option>log</option><option>metric</option><option>trace</option></select></label><label>Source<input name="source" maxLength={100} /></label><label>Payload contains<input name="q" maxLength={100} /></label><label>Trace ID<input name="trace_id" pattern="[0-9a-f]{32}" maxLength={32} /></label></>}
        <button><Search size={15} aria-hidden="true" /> Search</button>
      </form>
      {result.error ? <p className="notice" role="alert">{result.error}</p> : !result.data ? <p className="notice" role="status">Loading records…</p> : result.data.items.length === 0 ? <p className="notice">No matching records.</p> : <div className="table-scroll" tabIndex={0} aria-label="Records table"><table><thead><tr>{(view === 'incidents' ? ['Incident', 'Severity', 'Status', 'Assignee', 'Last seen'] : ['Event', 'Kind', 'Source', 'Observed at', 'Payload']).map(h => <th key={h} scope="col">{h}</th>)}</tr></thead><tbody>{result.data.items.map(row => 'title' in row ? <tr key={row.id}><td><button className="table-link" onClick={() => setSelected(row.id)}>#{row.id} {row.title}</button></td><td><span className={'severity ' + row.severity}>{row.severity}</span></td><td>{status(row.status)}</td><td>{row.assignee || 'Unassigned'}</td><td>{time(row.last_seen)}</td></tr> : <tr key={row.id}><td>#{row.id}</td><td>{row.kind}</td><td>{row.source}</td><td>{time(row.observed_at)}</td><td><details><summary>View payload</summary><pre>{JSON.stringify(row.payload, null, 2)}</pre></details></td></tr>)}</tbody></table></div>}
      <Pager cursor={cursor} next={result.data?.next_cursor} onChange={setCursor} />
    </section>
    {selected !== null && <Detail key={selected} token={token} id={selected} revision={revision} refresh={refresh} close={() => setSelected(null)} />}
  </>;
}

export default function Operations({ view }: { view: View }) {
  const [credential, setCredential] = useState('');
  const [session, setSession] = useState<{ token: string; origin: Origin } | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function signIn(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError('');
    try {
      const { origin } = await request<{ origin: Origin }>(credential, '/session', { signal: AbortSignal.timeout(8000) });
      if (origin !== 'real' && origin !== 'simulated') throw new Error('Invalid session response');
      setSession({ token: credential, origin }); setCredential('');
    } catch (e) { setError(e instanceof Error ? e.message : 'Sign-in failed'); }
    finally { setBusy(false); }
  }
  return <section className="content operations">{session ? <Dashboard key={view} token={session.token} origin={session.origin} view={view} signOut={() => setSession(null)} /> : <><h1>Operator access</h1><p>Use the operator credential for the real or simulated environment.</p><form className="panel login" onSubmit={signIn}><label>Operator token<input type="password" autoComplete="off" required value={credential} onChange={e => setCredential(e.target.value)} /></label><button disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>{error && <p role="alert">{error}</p>}</form></>}</section>;
}
