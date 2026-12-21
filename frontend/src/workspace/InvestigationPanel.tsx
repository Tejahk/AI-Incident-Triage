import { useEffect, useRef, useState } from 'react';
import { ArrowDownRight, BrainCircuit, RefreshCw } from 'lucide-react';
import { PUBLIC_DEMO_PROVIDER, type OpsClient } from './types';

type CitationHandler = (id: number, trigger: HTMLButtonElement) => void;
type Hypothesis = { cause: string; reasoning: string; uncertainty: string; evidence_ids: number[] };
type Recommendation = { action: string; rationale: string; evidence_ids: number[] };
export type Analysis = {
  id: number; provider: string; requested_model: string; model: string | null;
  fallback_reason?: string; fallback_post_sent?: boolean; status: string; inference_kind: 'none' | 'mock' | 'model'; error_code: string | null;
  result: { decision: string; uncertainty: string; hypotheses: Hypothesis[]; recommendations: Recommendation[] } | null;
  evidence: { event_id: number; service: string; kind: string }[];
  latency_ms: number | null; input_tokens: number | null; output_tokens: number | null; provider_attempts: number;
  created_at: string; review_status: string; review_notes: string | null; reviewer: string | null; reviewed_at: string | null;
};
export type History = { items: Analysis[]; enabled: boolean; configured_provider: string; next_cursor: number | null };
const active = (row: Analysis) => row.status === 'pending' || row.status === 'running';

function Citations({ ids, evidence, onCitation }: { ids: number[]; evidence: Analysis['evidence']; onCitation?: CitationHandler }) {
  return <ul className="citation-list" aria-label="Supporting evidence">{ids.map(id => {
    const record = evidence.find(item => item.event_id === id);
    return <li key={id}>{record && onCitation ? <button type="button" className="citation-link" onClick={event => onCitation(id, event.currentTarget)}><ArrowDownRight size={14} aria-hidden="true" /><span><strong>Event #{id}</strong> · {record.service} · {record.kind}</span></button> : <span><strong>Event #{id}</strong>{record ? <> · {record.service} · {record.kind}</> : ' · Not in analysis snapshot'}</span>}</li>;
  })}</ul>;
}

function AnalysisContent({ client, incidentId, onCitation }: { client: OpsClient; incidentId: number; onCitation?: CitationHandler }) {
  const path = '/incidents/' + incidentId + '/analyses';
  const [history, setHistory] = useState<History | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [cursor, setCursor] = useState<number | null>(null);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState('');
  const [loadError, setLoadError] = useState('');
  const [refreshing, setRefreshing] = useState(true);
  const [lastRefreshed, setLastRefreshed] = useState<Date | null>(null);
  const [busy, setBusy] = useState(false);
  const [requesting, setRequesting] = useState(false);
  const publicDemo = history?.configured_provider === PUBLIC_DEMO_PROVIDER;
  const activeRequest = useRef<AbortController | null>(null);
  useEffect(() => () => activeRequest.current?.abort(), [client, path]);
  const [notes, setNotes] = useState('');
  const refresh = () => { setRefreshing(true); setRevision(n => n + 1); };

  useEffect(() => {
    setRefreshing(true);
    setLoadError('');
    const controller = new AbortController();
    let live = true;
    let poll: number | undefined;
    const timeout = window.setTimeout(() => controller.abort(), 10000);
    client<History>( path + '?limit=10' + (cursor === null ? '' : '&before=' + cursor), { signal: controller.signal })
      .then(data => {
        if (!live) return;
        setHistory(data); setLastRefreshed(new Date());
        if (data.items.some(active)) poll = window.setTimeout(refresh, 2000);
      }).catch(e => { if (live) setLoadError(e instanceof Error ? e.message : 'Unable to load analysis'); })
      .finally(() => { window.clearTimeout(timeout); if (live) setRefreshing(false); });
    return () => { live = false; controller.abort(); window.clearTimeout(timeout); if (poll !== undefined) window.clearTimeout(poll); };
  }, [client, path, cursor, revision]);

  async function generate() {
    if (activeRequest.current) return;
    const controller = publicDemo ? new AbortController() : null;
    activeRequest.current = controller;
    setBusy(true); setRequesting(true); setError('');
    try {
      const row = await client<Analysis>( path, { method: 'POST', signal: controller?.signal ?? AbortSignal.timeout(10000) });
      setSelected(row.id); setCursor(null); setNotes(''); refresh();
    } catch (e) { setError(e instanceof Error ? e.message : 'Unable to queue analysis'); }
    finally { activeRequest.current = null; setBusy(false); setRequesting(false); }
  }

  async function review(id: number, decision: string) {
    setBusy(true); setError('');
    try {
      await client( path + '/' + id + '/review', { method: 'POST', body: JSON.stringify({ decision, notes }), signal: AbortSignal.timeout(10000) });
      setNotes(''); refresh();
    } catch (e) { setError(e instanceof Error ? e.message : 'Unable to record review'); }
    finally { setBusy(false); }
  }

  const row = history?.items.find(item => item.id === selected) ?? history?.items[0];
  const result = row?.result;
  const localAbstention = row?.inference_kind === 'none' && row.status === 'abstained' && row.provider_attempts === 0;
  const inferenceLabel = localAbstention ? 'LOCAL ABSTENTION · NO MODEL INFERENCE' : row?.inference_kind === 'mock' ? 'MOCK RESPONSE · NO MODEL INFERENCE' : row?.inference_kind === 'model' ? (publicDemo ? 'GENUINE GEMINI INFERENCE · UNVERIFIED HYPOTHESES' : 'MODEL INFERENCE · UNVERIFIED HYPOTHESES') : row?.provider === 'mock' ? 'MOCK REQUEST · NO MODEL INFERENCE' : 'NO VALIDATED MODEL RESULT';
  return <div className="analysis-body">
    <p>Advisory analysis of minimized incident evidence. No recovery actions are executed. Review all hypotheses against the original telemetry.</p>
    <div className="actions analysis-actions"><button disabled={!history?.enabled || busy || !!history?.items.some(active)} aria-busy={requesting} onClick={() => void generate()}><BrainCircuit size={16} aria-hidden="true" /> {publicDemo ? (requesting ? 'Requesting Gemini…' : 'Request Gemini analysis') : 'Request analysis'}</button><button className="secondary" disabled={refreshing} aria-busy={refreshing} onClick={refresh}><RefreshCw size={15} aria-hidden="true" /> {refreshing ? 'Refreshing analysis…' : 'Refresh analysis'}</button></div>
    <p role="status" className="analysis-refresh-status">
      {refreshing ? (history ? 'Refreshing analysis history… ' : 'Loading analysis history… ') : loadError ? 'Refresh failed. ' : ''}
      {lastRefreshed ? <>Last refreshed: <time dateTime={lastRefreshed.toISOString()}>{lastRefreshed.toLocaleString()}</time></> : 'Not refreshed yet.'}
    </p>
    {publicDemo && <p className="scope-note">Optional Gemini inference uses only sanitized synthetic scenario evidence. Shared limits: 5 admissions per rolling 24 hours, 1 per minute. No requests before your click. Inference is never retried.</p>}
    {publicDemo && requesting && <p role="status" className="inference-wait">Waiting for Gemini. Render Free may take about a minute to wake up. Quota-free readiness checks stop after 80 seconds; one inference request follows only if ready. The total deadline is 110 seconds.</p>}
    {publicDemo && requesting && <button type="button" className="secondary" onClick={() => activeRequest.current?.abort()}>Cancel Gemini request</button>}
    {history && <p className="scope-note">{history.enabled ? 'Configured provider: ' + (publicDemo ? 'Gemini (public scenario-only)' : history.configured_provider) + (history.configured_provider === 'mock' ? ' (mock, no model inference)' : '') : 'Analysis is disabled for this origin.'}</p>}
    {loadError && <p role="alert">{loadError}</p>}
    {error && <p role="alert">{error}</p>}
    {!history ? null : history.items.length === 0 ? <p>No analysis requests on this page.</p> : <>
      <div className="analysis-history"><label>Analysis history<select value={row?.id ?? ''} onChange={e => { setSelected(Number(e.target.value)); setNotes(''); }}>{history.items.map(item => <option value={item.id} key={item.id}>#{item.id} · {item.status} · {new Date(item.created_at).toLocaleString()}</option>)}</select></label><button className="secondary" disabled={cursor === null} onClick={() => { setCursor(null); setSelected(null); setNotes(''); }}>Latest</button><button className="secondary" disabled={history.next_cursor === null} onClick={() => { setCursor(history.next_cursor); setSelected(null); setNotes(''); }}>Older</button></div>
      {row && <div className="analysis-result">
        <div className={'origin-banner ' + (row.inference_kind === 'model' ? 'real' : 'simulated')}><strong>{inferenceLabel}</strong> {row.status}</div>
        {row.fallback_reason && <p role="status">Deterministic mock fallback: {row.fallback_reason} {row.fallback_post_sent === false ? 'No inference POST was sent.' : 'A live attempt may have consumed quota.'}</p>}
        <dl className="analysis-metadata"><div><dt>Model</dt><dd>{localAbstention ? 'Not invoked' : row.model ?? row.requested_model}</dd></div><div><dt>Latency</dt><dd>{row.latency_ms === null ? 'Unavailable' : row.latency_ms + ' ms'}</dd></div><div><dt>Tokens in / out</dt><dd>{row.input_tokens ?? 'Unavailable'} / {row.output_tokens ?? 'Unavailable'}</dd></div><div><dt>Provider attempts</dt><dd>{row.provider_attempts}</dd></div><div><dt>Evidence snapshot</dt><dd>{row.evidence.length} records</dd></div></dl>
        {active(row) && <p role="status">Analysis {row.status}. {loadError ? 'Automatic refresh paused; use Refresh analysis to retry.' : 'Refreshing automatically.'}</p>}
        {row.error_code && <p role="alert">Analysis failed: {row.error_code.replaceAll('_', ' ')}. No findings are available.</p>}
        {result && <>
          <h4>{result.decision === 'abstained' ? 'Abstained' : 'Uncertainty and limitations'}</h4><p>{result.uncertainty}</p>
          {!!result.hypotheses.length && <><h4>Ranked root-cause hypotheses</h4><ol className="hypotheses">{result.hypotheses.map((h, i) => <li key={i}><div className="detail-meta"><strong>{h.cause}</strong><span>Uncertainty: {h.uncertainty}</span></div><p>{h.reasoning}</p><Citations ids={h.evidence_ids} evidence={row.evidence} onCitation={onCitation} /></li>)}</ol></>}
          {!!result.recommendations.length && <><h4>Recovery recommendations (human review required)</h4><ul className="hypotheses">{result.recommendations.map((r,i) => <li key={i}><strong>{r.action}</strong><p>{r.rationale}</p><Citations ids={r.evidence_ids} evidence={row.evidence} onCitation={onCitation} /></li>)}</ul></>}
          <details className="evidence-snapshot"><summary>Redacted evidence snapshot</summary><pre>{JSON.stringify(row.evidence,null,2)}</pre></details>
          <div className="review-panel"><h4>Human review</h4><p>Status: <strong>{row.review_status}</strong>. Review does not change incident status or execute recommendations.</p>
            {row.review_status === 'pending' ? <form onSubmit={e => { e.preventDefault(); void review(row.id,'accepted'); }}><label>Review notes<textarea value={notes} required maxLength={1000} onChange={e => setNotes(e.target.value)} /></label><div className="actions"><button disabled={busy || !notes.trim()}>Accept analysis review</button><button type="button" className="secondary" disabled={busy || !notes.trim()} onClick={() => void review(row.id,'rejected')}>Reject analysis</button></div></form> : <p>{row.review_notes} · {row.reviewer} {row.reviewed_at && new Date(row.reviewed_at).toLocaleString()}</p>}
          </div>
        </>}
      </div>}
    </>}
  </div>;
}

export default function AnalysisPanel({ client, incidentId, onCitation }: { client: OpsClient; incidentId: number; onCitation?: CitationHandler }) {
  const [open, setOpen] = useState(false);
  return <section className="analysis-panel" aria-label="Incident analysis"><div className="analysis-heading"><h3><BrainCircuit size={18} aria-hidden="true" /> Incident analysis</h3><button className="secondary" aria-expanded={open} onClick={() => setOpen(value => !value)}>{open ? 'Hide analysis' : 'Open analysis'}</button></div>{open && <AnalysisContent client={client} incidentId={incidentId} onCitation={onCitation} />}</section>;
}
