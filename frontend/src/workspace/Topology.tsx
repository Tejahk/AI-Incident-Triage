import { useState } from 'react';
import { Database, Server, Network, Workflow, Plus, Minus, RotateCcw } from 'lucide-react';
import type { OpsClient, Run } from './types';
import { useData } from './Records';
import type { Event, Incident, Page } from './Records';

const nodes = [
  { id: 'api-gateway', name: 'API Gateway', icon: Network, x: 36, y: 135 },
  { id: 'auth-service', name: 'Auth Service', icon: Server, x: 270, y: 45 },
  { id: 'worker', name: 'Worker', icon: Workflow, x: 270, y: 225 },
  { id: 'postgres-primary', name: 'PostgreSQL', icon: Database, x: 504, y: 135 },
] as const;
type Payload = { trace_id?: string; unit?: string; status?: string; severity?: string; duration_ms?: number; name?: string; value?: number; message?: string; operation?: string; attributes?: Record<string, unknown> };
function payload(e: Event): Payload { return e.payload && typeof e.payload === 'object' ? e.payload as Payload : {}; }
function service(e:Event) {
  const name=payload(e).attributes?.['service.name'];
  return typeof name==='string'?name:e.source;
}
function trace(e:Event) {
  const p=payload(e);
  const id=p.trace_id??p.attributes?.trace_id;
  return typeof id==='string'&&/^[0-9a-f]{32}$/.test(id)&&!/^0+$/.test(id)?id:null;
}
export function signalState(events: Event[]) {
  let healthy = false, degraded = false;
  for (const e of events) {
    const p = payload(e);
    if (p.status === 'error' || ['ERROR','FATAL'].includes(p.severity ?? '')) return 'failed';
    if (p.severity === 'WARN' || (p.duration_ms ?? 0) >= 1000 || (p.name === 'memory.used' && p.unit === 'percent' && (p.value ?? 0) >= 90) || (p.name === 'http.probe.duration' && p.unit === 'ms' && (p.value ?? 0) >= 1000)) degraded = true;
    else if (p.status === 'ok' && typeof p.duration_ms === 'number') healthy = true;
  }
  return degraded ? 'degraded' : healthy ? 'healthy' : 'unknown';
}
export default function Topology({ client, run, revision, inspect, compact = false, demo = false }: { client: OpsClient; run: Run | null; revision: number; inspect: (id: number) => void; compact?: boolean; demo?: boolean }) {
  const {data,error} = useData<Page<Event>>(client, '/telemetry?limit=100' + (run ? '&trace_id=' + run.trace_id : ''), revision);
  const incidentPage=useData<Page<Incident & {correlation_key?:string}>>(client,run||compact?null:'/incidents?limit=100',revision);
  const [selected, setSelected] = useState<string>('api-gateway');
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({x:0,y:0});
  const [drag, setDrag] = useState<{x:number;y:number} | null>(null);
  const events = (data?.items ?? []).filter(e => service(e) === selected);
  const traces = new Set(events.map(trace).filter(Boolean));
  const correlated = nodes.filter(n => n.id !== selected && (data?.items ?? []).some(e => service(e) === n.id && trace(e) && traces.has(trace(e))));
  const incidentLinks=run?.incident_id!=null?[run.incident_id]:(incidentPage.data?.items??[]).filter(i=>i.correlation_key?.startsWith('trace:')&&traces.has(i.correlation_key.slice(6))).map(i=>i.id);
  const adjust = (delta: number) => setZoom(z => Math.max(.55, Math.min(1.8, z + delta)));
  return <section className={'panel topology '+(compact ? 'compact' : '')}><div className="panel-heading"><h2><Network size={17}/> Service topology</h2><span>{run ? 'Selected simulated trace' : 'Recent scoped observations'}</span></div>
    <div className="graph-toolbar"><span>{demo || run ? "Simulated reference links" : "Configured reference links"} · not discovered dependencies</span><div className="actions"><button className="secondary icon-button" aria-label="Zoom in" onClick={() => adjust(.15)}><Plus size={16}/></button><button className="secondary icon-button" aria-label="Zoom out" onClick={() => adjust(-.15)}><Minus size={16}/></button><button className="secondary icon-button" aria-label="Reset graph view" onClick={() => { setZoom(1); setPan({x:0,y:0}); }}><RotateCcw size={16}/></button></div></div>
    <div className="graph" tabIndex={0} aria-label="Pan topology with arrow keys or drag background" onKeyDown={e => { if (e.target !== e.currentTarget) return; const d={ArrowLeft:[-25,0],ArrowRight:[25,0],ArrowUp:[0,-25],ArrowDown:[0,25]}[e.key]; if (d) {e.preventDefault();setPan(p=>({x:p.x+d[0],y:p.y+d[1]}));} }} onPointerDown={e=>{if ((e.target as HTMLElement).closest('button')) return; e.currentTarget.setPointerCapture(e.pointerId);setDrag({x:e.clientX-pan.x,y:e.clientY-pan.y});}} onPointerMove={e=>{if(drag)setPan({x:e.clientX-drag.x,y:e.clientY-drag.y});}} onPointerUp={()=>setDrag(null)} onPointerCancel={()=>setDrag(null)}>
      <div className="graph-canvas" style={{transform:`translate(${pan.x}px,${pan.y}px) scale(${zoom})`}}>
        <svg viewBox="0 0 700 330" preserveAspectRatio="none" aria-hidden="true" className="graph-edges"><path d="M 190 170 L 270 80 M 190 170 L 270 260 M 424 80 L 504 170 M 424 260 L 504 170" /></svg>
        {nodes.map(n => { const state=signalState((data?.items ?? []).filter(e => service(e) === n.id)); return <button key={n.id} className={'graph-node '+state+(selected===n.id?' selected':'')} style={{left:(n.x/700*100)+'%',top:(n.y/330*100)+'%'}} onClick={()=>setSelected(n.id)} aria-pressed={n.id===selected}><n.icon size={19}/><span><strong>{n.name}</strong><small>{state}</small></span></button>; })}
      </div>
    </div>
    <div className="graph-legend">{['healthy','degraded','failed','unknown'].map(s=><span key={s} className={s}><i/>{s}</span>)}</div>
    <div className="node-evidence"><h3>{nodes.find(n=>n.id===selected)?.name} · observed evidence</h3><p>{compact ? 'Sampled signal state; not a liveness check.' : demo ? 'Deterministic simulated observations.' : 'State is inferred from the bounded telemetry sample, not a liveness check.'} {!compact && 'Shared trace IDs indicate correlation, not causation.'}</p>{correlated.length > 0 && <p><strong>Observed shared-trace correlation:</strong> {correlated.map(n=>n.name).join(", ")}.</p>}{error ? <p role="alert">{error}</p> : !data ? <p role="status">Loading observations…</p> : !events.length ? <p>No matching observations.</p> : <ul>{events.slice(0,compact?2:12).map(e=><li key={e.id}><details><summary>Event #{e.id} · {e.kind} · {payload(e).severity ?? payload(e).status ?? payload(e).name ?? 'record'}</summary><pre>{JSON.stringify(e.payload,null,2)}</pre></details></li>)}</ul>}{incidentLinks.slice(0,5).map(id=><button key={id} className="secondary" onClick={()=>inspect(id)}>Open linked incident #{id}</button>)}</div>
  </section>;
}
