import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import type { OpsClient } from './types';
import AnalysisPanel from './InvestigationPanel';
import { ChevronRight, LogOut, RefreshCw, Search } from 'lucide-react';

import type { Origin, View } from './types';
export type IncidentSelection = { id: number; request: number };
export type Page<T> = { items: T[]; next_cursor: number | null };
export type Incident = { id: number; title: string; rule: string; severity: string; status: string; assignee: string | null; resolution: string | null; last_seen: string; evidence_count?: number; evidence_services?: number };
export type Event = { id: number; source: string; kind: string; observed_at: string; payload: unknown };
export type Timeline = { id: number; action: string; actor: string; recorded_at: string; details: unknown; event_pk: number | null; source: string | null; kind: string | null; observed_at: string | null; payload: unknown };
export type Summary = { incidents: { open: number; in_progress: number; resolved: number; critical_active: number }; telemetry_last_24h: Record<string, number>; detection: { pending: number; dead: number } };

export function useData<T>(client: OpsClient, path: string | null, revision: number | string, retainSameQuery = false) {
  const [state, setState] = useState<{ data?: T; error?: string; key: string; client?: OpsClient; path?: string }>({ key: '' });
  const key = path + ':' + revision;
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort(), 10000);
    client<T>(path, { signal: controller.signal }).then(data => {
      if (active) setState({ data, key, client, path });
    }).catch(error => {
      if (active) setState({ error: error instanceof Error ? error.message : 'Request failed', key, client, path });
    }).finally(() => window.clearTimeout(timeout));
    return () => { active = false; controller.abort(); window.clearTimeout(timeout); };
  }, [client, path, revision, key]);
  const sameQuery = path !== null && state.client === client && state.path === path;
  if (sameQuery && state.key === key) return { key, data: state.data, error: state.error, refreshing: false };
  // A revision-only refresh may retain the displayed page and cursor. Never
  // reuse records for another client, filter, cursor or endpoint.
  if (retainSameQuery && sameQuery && state.data !== undefined) return { key, data: state.data, error: undefined, refreshing: true };
  return { key, data: undefined, error: undefined, refreshing: false };
}

const time = (value: string) => new Date(value).toLocaleString();
const status = (value: string) => value.replaceAll('_', ' ');
const severities = ['low', 'medium', 'high', 'critical'];

function Pager({ cursor, next, onChange }: { cursor: number | null; next?: number | null; onChange: (value: number | null) => void }) {
  return <div className="pager"><button className="secondary" disabled={cursor === null} onClick={() => onChange(null)}>First page</button><button disabled={next == null} onClick={() => onChange(next ?? null)}>Next page <ChevronRight size={15} aria-hidden="true" /></button></div>;
}

function TimelineRecord({ entry, expanded = false }: { entry: Timeline; expanded?: boolean }) {
  return <><strong>{status(entry.action)}</strong><small>{time(entry.recorded_at)} · {entry.actor}</small>{entry.event_pk ? <><p>Event #{entry.event_pk} · {entry.source} · {entry.kind} · {entry.observed_at && time(entry.observed_at)}</p><details open={expanded || undefined}><summary>Telemetry evidence</summary><pre>{JSON.stringify(entry.payload, null, 2)}</pre></details></> : <pre>{JSON.stringify(entry.details, null, 2)}</pre>}</>;
}

/** Exact, incident-scoped lookup; independent of the timeline's current cursor. */
function CitedEvidence({ client, incidentId, eventId, retry, close }: { client: OpsClient; incidentId: number; eventId: number; retry: () => void; close: () => void }) {
  const result = useData<Page<Timeline>>(client, '/incidents/' + incidentId + '/timeline?limit=1&event_id=' + eventId, 0);
  const target = result.data?.items.find(entry => entry.event_pk === eventId && entry.source !== null && entry.kind !== null);
  const ref = useRef<HTMLElement>(null);
  // A new click remounts this region, including repeated clicks of the same ID.
  // Reposition after loading so the expanded record, not a placeholder, is visible.
  useLayoutEffect(() => {
    ref.current?.focus({ preventScroll: true });
    ref.current?.scrollIntoView?.({ block: 'start', behavior: 'auto' });
  }, [result.data, result.error]);
  return <section ref={ref} tabIndex={-1} className="cited-evidence" aria-label={'Cited evidence event #' + eventId}>
    <div className="cited-evidence-heading"><h4>Cited evidence · Event #{eventId}</h4><button type="button" className="secondary" onClick={close}>Dismiss evidence</button></div>
    {result.error ? <><p role="alert">Unable to load cited evidence. Retry or inspect the incident timeline.</p><button type="button" className="secondary" onClick={retry}>Retry evidence</button></> :
      !result.data ? <p role="status">Loading cited evidence…</p> :
      !target ? <p role="alert">Event #{eventId} is unavailable in this incident timeline.</p> :
      <div className="cited-evidence-record"><TimelineRecord entry={target} expanded /></div>}
  </section>;
}

export function Detail({ client, id, request, revision, refresh, close }: { client: OpsClient; id: number; request: number; revision: number; refresh: () => void; close: () => void }) {
  const panelRef=useRef<HTMLElement>(null);
  // Each explicit open, including reopening the same ID, moves focus to the
  // stable detail header. No async register/summary content precedes this panel.
  useLayoutEffect(() => {
    panelRef.current?.focus({ preventScroll: true });
    panelRef.current?.scrollIntoView?.({ block: 'start', behavior: 'auto' });
  }, [id, request]);
  const detail = useData<Incident>(client, '/incidents/' + id, revision);
  const [cursor, setCursor] = useState<number | null>(null);
  const [citation, setCitation] = useState<{ client: OpsClient; eventId: number; request: number; trigger: HTMLButtonElement } | null>(null);
  const currentCitation = citation?.client === client ? citation : null;
  function openCitation(eventId: number, trigger: HTMLButtonElement) {
    setCitation(previous => ({ client, eventId, trigger, request: (previous?.request ?? 0) + 1 }));
  }
  function dismissCitation() {
    setCitation(null);
    // Return keyboard users to the invoking citation, when it still exists.
    if (currentCitation?.trigger.isConnected) currentCitation.trigger.focus();
    else panelRef.current?.focus();
  }
  const timeline = useData<Page<Timeline>>(client, '/incidents/' + id + '/timeline?limit=25' + (cursor ? '&before=' + cursor : ''), revision);
  const [assignee, setAssignee] = useState('');
  const [resolution, setResolution] = useState('');
  const [severity, setSeverity] = useState('high');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function change(action: string, fields: Record<string, string> = {}) {
    setBusy(true); setError('');
    try {
      await client( '/incidents/' + id + '/workflow', { method: 'POST', body: JSON.stringify({ action, ...fields }), signal: AbortSignal.timeout(10000) });
      setCursor(null); refresh();
    } catch (e) { setError(e instanceof Error ? e.message : 'Workflow failed'); }
    finally { setBusy(false); }
  }
  const item = detail.data;
  return <section ref={panelRef} tabIndex={-1} className="panel detail" aria-label="Incident detail" aria-busy={!detail.data && !detail.error}><div className="panel-heading"><h2>Incident #{id}</h2><button className="secondary" onClick={close}>Close</button></div>
    {detail.error ? <div className="detail-body"><p role="alert">{detail.error}</p><button className="secondary" onClick={refresh}>Retry incident details</button></div> : !item ? <p className="notice" role="status">Loading incident…</p> : <div className="detail-body">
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
      <AnalysisPanel client={client} incidentId={id} onCitation={openCitation} />
      <h3>Evidence and activity timeline</h3>
      {currentCitation && <CitedEvidence key={currentCitation.request} client={client} incidentId={id} eventId={currentCitation.eventId} retry={() => openCitation(currentCitation.eventId, currentCitation.trigger)} close={dismissCitation} />}
      {timeline.error ? <p role="alert">{timeline.error}</p> : !timeline.data ? <p role="status">Loading timeline…</p> : <ol className="timeline">{timeline.data.items.map(entry => <li key={entry.id}><TimelineRecord entry={entry} /></li>)}</ol>}
      <Pager cursor={cursor} next={timeline.data?.next_cursor} onChange={setCursor} />
    </div>}
  </section>;
}

export function Dashboard({ client, origin, view, signOut, beforeRecords, afterRecords, externalRevision = 0, detectedIncidentId, selection, onSelectIncident, demo = false, experimentalInference = false }: { client: OpsClient; origin: Origin; view: View; signOut?: () => void; beforeRecords?: ReactNode; afterRecords?: ReactNode; externalRevision?: number; detectedIncidentId?: number | null; selection?: IncidentSelection | null; onSelectIncident?: (id: number | null) => void; demo?: boolean; experimentalInference?: boolean }) {
  const [localRevision, setRevision] = useState(0);
  const revision = localRevision + externalRevision;
  const [cursor, setCursor] = useState<number | null>(null);
  const [filters, setFilters] = useState('');
  const [localSelection, setLocalSelection] = useState<IncidentSelection | null>(null);
  const current = selection === undefined ? localSelection : selection;
  const selected = current?.id ?? null;
  function setSelected(id: number | null) {
    if (onSelectIncident) onSelectIncident(id);
    else setLocalSelection(previous => id === null ? null : { id, request: (previous?.request ?? 0) + 1 });
  }
  // A simulation status read can observe the detector's incident after the
  // concurrent register read. Refresh the register when the run gains an ID,
  // and on explicit navigation, independently of the current filter/page.
  const observedRevision = revision + ':' + (detectedIncidentId ?? '');
  const summary = useData<Summary>(client, '/summary', observedRevision);
  const registerRevision = observedRevision + ':' + (current?.id ?? '') + ':' + (current?.request ?? '');
  const result = useData<Page<Incident | Event>>(client, '/' + view + '?limit=25' + filters + (cursor ? '&before=' + cursor : ''), registerRevision, view === 'incidents');
  const refresh = () => setRevision(x => x + 1);
  const [autoRefresh,setAutoRefresh]=useState(false);
  useEffect(()=>{
    if(view!=='telemetry'||!autoRefresh)return;
    const timer=window.setInterval(()=>setRevision(x=>x+1),10000);
    return ()=>window.clearInterval(timer);
  },[autoRefresh,view]);
  function search(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); const params = new URLSearchParams();
    for (const [k, v] of new FormData(e.currentTarget)) if (typeof v === 'string' && v.trim()) params.set(k, v.trim());
    setCursor(null); setSelected(null); setFilters(params.size ? '&' + params.toString() : ''); refresh();
  }
  const counts = summary.data;
  return <div className="dashboard-layout">
    <div className="page-heading"><div><h1>{view === 'incidents' ? 'Command Center' : 'Live Telemetry'}</h1><p>{demo ? "Local demo records" : "Database records"} · {origin === 'real' ? 'Real telemetry only' : 'Simulated telemetry only'}</p></div><div className="actions">{view==="telemetry"&&<button className="secondary" aria-pressed={autoRefresh} onClick={()=>setAutoRefresh(v=>!v)}>Auto refresh: {autoRefresh?"on":"off"}</button>}<button className="secondary" onClick={refresh}><RefreshCw size={15} aria-hidden="true" /> Refresh</button>{signOut && <button className="secondary" onClick={signOut}><LogOut size={15} aria-hidden="true" /> Sign out</button>}</div></div>
    <div className={'origin-banner ' + origin}><strong>{origin === 'real' ? 'REAL DATA' : 'SIMULATED DATA'}</strong> {origin === 'real' ? 'Collector-authenticated origin' : demo ? <><strong>{experimentalInference ? "EXPERIMENTAL DEMO" : "DETERMINISTIC DEMO"}</strong> {experimentalInference ? "Synthetic session data; optional bounded Gemini inference." : "No backend or model inference."} Reload clears session changes.</> : 'Test and load-generated records'}</div>
    {view === 'incidents' && current && <Detail key={current.id} client={client} id={current.id} request={current.request} revision={revision} refresh={refresh} close={() => setSelected(null)} />}
    {summary.error ? <p className="notice" role="alert">{summary.error}</p> : !counts ? <p role="status">Loading database summary…</p> : <><div className="metrics">{([['Open incidents', counts.incidents.open], ['Investigating', counts.incidents.in_progress], ['Critical active', counts.incidents.critical_active], ['Resolved', counts.incidents.resolved]] as const).map(([label, value]) => <div className="metric" key={label}><span>{label}</span><strong>{value.toLocaleString()}</strong></div>)}</div><p className="scope-note">Detection jobs: {counts.detection.pending} pending, {counts.detection.dead} dead · Last 24 hours: {counts.telemetry_last_24h.log ?? 0} logs, {counts.telemetry_last_24h.metric ?? 0} metrics, {counts.telemetry_last_24h.trace ?? 0} traces</p></>}
    {beforeRecords}
    <section className="panel records"><div className="panel-heading"><h2>{view === 'incidents' ? 'Incident register' : 'Telemetry records'}</h2><span role="status">{result.refreshing ? 'Refreshing incident register…' : 'Newest first'}</span></div>
      <form className="filters" onSubmit={search}>
        {view === 'incidents' ? <><label>Status<select name="status"><option value="">All statuses</option><option value="open">Open</option><option value="in_progress">In progress</option><option value="resolved">Resolved</option></select></label><label>Severity<select name="severity"><option value="">All severities</option>{severities.map(s => <option key={s}>{s}</option>)}</select></label></> : <><label>Kind<select name="kind" aria-label="Kind"><option value="">All kinds</option><option>log</option><option>metric</option><option>trace</option></select></label><label>Source<input name="source" maxLength={100} /></label><label>Payload contains<input name="q" maxLength={100} /></label><label>Trace ID<input name="trace_id" pattern="[0-9a-f]{32}" maxLength={32} /></label></>}
        <button><Search size={15} aria-hidden="true" /> Search</button>
      </form>
      {view === 'incidents' && selected !== null && !result.refreshing && result.data && !result.data.items.some(row => row.id === selected) && <p className="notice">Incident #{selected} is outside the current register page or filters. <button className="table-link" onClick={() => setSelected(selected)}>Return to incident #{selected}</button></p>}
      {result.error ? <p className="notice" role="alert">{result.error}</p> : !result.data ? <p className="notice" role="status">Loading records…</p> : result.data.items.length === 0 ? <p className="notice">No matching records.</p> : <div className="table-scroll" tabIndex={0} aria-label="Records table"><table><thead><tr>{(view === 'incidents' ? ['Incident', 'Severity', 'Status', 'Assignee', 'Last seen'] : ['Event', 'Kind', 'Source', 'Observed at', 'Payload']).map(h => <th key={h} scope="col">{h}</th>)}</tr></thead><tbody>{result.data.items.map(row => 'title' in row ? <tr key={row.id}><td><button className="table-link" onClick={() => setSelected(row.id)}>#{row.id} {row.title}</button></td><td><span className={'severity ' + row.severity}>{row.severity}</span></td><td>{status(row.status)}</td><td>{row.assignee || 'Unassigned'}</td><td>{time(row.last_seen)}</td></tr> : <tr key={row.id}><td>#{row.id}</td><td>{row.kind}</td><td>{row.source}</td><td>{time(row.observed_at)}</td><td><details><summary>View payload</summary><pre>{JSON.stringify(row.payload, null, 2)}</pre></details></td></tr>)}</tbody></table></div>}
      <Pager cursor={cursor} next={result.data?.next_cursor} onChange={setCursor} />
    </section>
    {afterRecords}
  </div>;
}
