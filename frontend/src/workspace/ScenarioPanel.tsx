import { useEffect, useRef, useState } from 'react';
import { Play, RotateCcw, Square, RefreshCw } from 'lucide-react';
import scenarios from '../data/scenarios.json';
import type { OpsClient, Run } from './types';
import { useData } from './Records';

export default function ScenarioPanel({ client, revision, refresh, run, choose, inspect, topology }: {
  client: OpsClient; revision: number; refresh: () => void; run: Run | null;
  choose: (run: Run | null) => void; inspect: (id: number) => void; topology: () => void;
}) {
  const [scenario, setScenario] = useState<keyof typeof scenarios>('db_timeout');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const retry = useRef<{ key: string; id: string } | null>(null);
  const polls = useRef(0);
  const { data, error: loadError } = useData<{ items: Run[] }>(client, '/simulations', revision);
  const selected = data?.items.find(r => r.id === run?.id) ?? run ?? data?.items[0] ?? null;
  useEffect(() => {
    if (selected && (selected.id !== run?.id || selected.job_state !== run?.job_state || selected.incident_id !== run?.incident_id || selected.reset_at !== run?.reset_at)) choose(selected);
  }, [selected, run, choose]);
  useEffect(() => {
    if (!selected || selected.reset_at || selected.job_state === 'dead' || selected.incident_id !== null || polls.current >= 20) return;
    const timer = window.setTimeout(() => { polls.current++; refresh(); }, 1000);
    return () => window.clearTimeout(timer);
  }, [selected, revision, refresh]);
  async function change(action: 'start' | 'replay' | 'reset') {
    if (action !== 'start' && !selected) return;
    setBusy(true); setError('');
    const body: Record<string,string> = { action };
    if (action === 'start') body.scenario = scenario; else body.run_id = selected!.id;
    if (action !== 'reset') {
      const key = JSON.stringify(body);
      if (retry.current?.key !== key) retry.current = { key, id: crypto.randomUUID() };
      body.request_id = retry.current.id;
    }
    try {
      const result = await client<Run>('/simulate', { method: 'POST', body: JSON.stringify(body), signal: AbortSignal.timeout(10000) });
      retry.current = null; polls.current = 0; choose(result); refresh();
    } catch (e) { setError((e instanceof Error ? e.message : 'Simulation failed') + ' Retry the same action to reuse its request ID.'); }
    finally { setBusy(false); }
  }
  return <section className="panel simulator">
    <div className="panel-heading"><h2><Play size={17} /> Scenario simulator</h2><span>Simulated origin only</span></div>
    <div className="sim-body">
      <label>Scenario<select aria-label="Scenario" value={scenario} onChange={e => setScenario(e.target.value as keyof typeof scenarios)}>{Object.entries(scenarios).map(([key,value]) => <option key={key} value={key}>{value.title}</option>)}</select></label>
      <p>{scenarios[scenario].description}</p>
      <div className="actions"><button disabled={busy} onClick={() => void change('start')}><Play size={15} /> Start scenario</button><button className="secondary" disabled={busy || !selected} onClick={() => void change('replay')}><RotateCcw size={15} /> Replay</button><button className="secondary" disabled={busy || !selected || !!selected.reset_at} onClick={() => void change('reset')}><Square size={14} /> Reset run</button></div>
      <p className="scope-note">Reset ends the selected run; accepted events, incidents and reviews are retained. Replay creates a new trace.</p>
      {data?.items.length ? <label>Recent runs<select aria-label="Recent runs" value={selected?.id || ''} onChange={e => { polls.current = 0; choose(data.items.find(r => r.id === e.target.value) ?? null); }}>{data.items.map(r => <option key={r.id} value={r.id}>{scenarios[r.scenario as keyof typeof scenarios]?.title ?? r.scenario} · {r.id.slice(0,8)}{r.reset_at ? ' · reset' : ''}</option>)}</select></label> : null}
      {selected && <div className="run-state" role="status"><strong>{selected.reset_at ? 'Reset' : selected.job_state}</strong><span>{selected.event_count} synthetic events · {selected.incident_id === null ? 'Incident pending or not detected' : 'Incident #' + selected.incident_id}</span><div className="actions"><button className="secondary" disabled={selected.incident_id === null} onClick={() => inspect(selected.incident_id!)}>View incident</button><button className="secondary" onClick={topology}>View topology</button><button className="secondary" aria-label="Refresh run" onClick={() => { polls.current = 0; refresh(); }}><RefreshCw size={14}/></button></div></div>}
      {(error || loadError) && <p role="alert">{error || loadError}</p>}
    </div>
  </section>;
}
