import { useCallback, useState } from 'react';
import type { ReactNode } from 'react';
import { Activity, Database, Network, BarChart3, History, ShieldCheck, LogOut, RefreshCw, Menu } from 'lucide-react';
import type { OpsClient, Origin, Section, Run, AuditEntry } from './types';
import { Dashboard, useData } from './Records';
import type { IncidentSelection } from './Records';
import ScenarioPanel from './ScenarioPanel';
import Topology from './Topology';
import Evaluation, { HistoricalBenchmark } from './Evaluation';

const navigation = [
  { id:'command', label:'Command Center', icon:Activity },
  { id:'telemetry', label:'Live Telemetry', icon:Database },
  { id:'topology', label:'Service Topology', icon:Network },
  { id:'evaluation', label:'AI Evaluation & Benchmarks', icon:BarChart3 },
  { id:'audit', label:'Audit History', icon:History },
] as const;
function Audit({client,revision,refresh,inspect,simulated}:{client:OpsClient;revision:number;refresh:()=>void;inspect:(id:number)=>void;simulated:boolean}) {
  const {data,error}=useData<{items:(AuditEntry & {id:string})[]}>(client,'/audit?limit=50',revision);
  const simulations=useData<{items:Run[]}>(client,simulated?'/simulations':null,revision);
  return <><div className="page-heading"><div><h1>Audit History</h1><p>Latest scoped workflow and analysis review records</p></div><button className="secondary" onClick={refresh}><RefreshCw size={15}/> Refresh</button></div><section className="panel"><div className="panel-heading"><h2>Activity ledger</h2><span>Latest 50</span></div>{error?<p role="alert" className="notice">{error}</p>:!data?<p role="status" className="notice">Loading audit history…</p>:!data.items.length?<p className="notice">No recorded actions.</p>:<div className="table-scroll" tabIndex={0}><table><thead><tr><th>Action</th><th>Incident</th><th>Actor</th><th>Recorded at</th><th>Details</th></tr></thead><tbody>{data.items.map(a=><tr key={a.id}><td>{a.action.replaceAll('_',' ')}</td><td><button className="table-link" onClick={()=>inspect(a.incident_id)}>#{a.incident_id}</button></td><td>{a.actor}</td><td>{new Date(a.recorded_at).toLocaleString()}</td><td><details><summary>View details</summary><pre>{JSON.stringify(a.details,null,2)}</pre></details></td></tr>)}</tbody></table></div>}</section>{simulated&&<section className="panel records"><div className="panel-heading"><h2>Simulator run history</h2><span>Last 20 runs</span></div>{simulations.error?<p role="alert" className="notice">{simulations.error}</p>:<div className="detail-body">{simulations.data?.items.map(r=><p key={r.id}><strong>{r.scenario.replaceAll('_',' ')}</strong> · {r.id.slice(0,8)} · {r.job_state} · {new Date(r.created_at).toLocaleString()}{r.reset_at&&' · reset '+new Date(r.reset_at).toLocaleString()}</p>)??'Loading runs…'}</div>}</section>}</>;
}
export default function ProductWorkspace({client,origin,demo=false,experimentalInference=false,access,health,signOut}:{client:OpsClient|null;origin:Origin|null;demo?:boolean;experimentalInference?:boolean;access?:ReactNode;health?:ReactNode;signOut?:()=>void}) {
  const [section,setSection]=useState<Section>('command');
  const [menu,setMenu]=useState(false);
  const [revision,setRevision]=useState(0);
  const [selection,setSelection]=useState<IncidentSelection|null>(null);
  const [run,setRun]=useState<Run|null>(null);
  const refresh=useCallback(()=>setRevision(x=>x+1),[]);
  const choose=useCallback((r:Run|null)=>setRun(r),[]);
  function navigate(s:Section){setSection(s);setMenu(false);window.scrollTo(0,0);}
  function selectIncident(id: number | null) {
    setSelection(previous => id === null ? null : { id, request: (previous?.request ?? 0) + 1 });
  }
  // Only ordinary section navigation scrolls to the top. Incident navigation
  // lets the detail panel own focus/scroll, including repeated opens.
  function inspect(id:number){selectIncident(id);setSection('command');setMenu(false);}
  const nav=navigation.find(n=>n.id===section)!;
  return <div className="workspace"><a className="skip-link" href="#main">Skip to content</a><aside className="sidebar"><div className="brand"><div className="brand-mark"><Activity size={22}/></div><div>Incident Triage<small>OBSERVABILITY</small></div><button className="mobile-menu secondary" aria-expanded={menu} aria-label="Toggle navigation" onClick={()=>setMenu(v=>!v)}><Menu size={20}/></button></div><nav className={menu?'open':''} aria-label="Workspace">{navigation.map(n=><button key={n.id} className={section===n.id?'nav-active':'nav-item'} aria-current={section===n.id?'page':undefined} onClick={()=>navigate(n.id)}><n.icon size={18}/>{n.label}</button>)}</nav><div className="sidebar-footer"><ShieldCheck size={16}/> {demo?(experimentalInference?'Experimental inference demo':'Local deterministic demo'):'Origin-scoped operations'}<a href="https://github.com/Tejahk/AI-Incident-Triage">Source repository</a></div></aside><main id="main" tabIndex={-1}><header className="topbar"><span>Workspace <span aria-hidden="true">/</span> <strong>{nav.label}</strong></span><div className="actions"><span className={'session-label '+(origin==='simulated'?'simulated':'')}>{demo?'DEMO · SIMULATED':origin?origin.toUpperCase()+' ORIGIN':'SIGNED OUT'}</span>{signOut&&client&&<button className="secondary" onClick={()=>{setRun(null);setSelection(null);setSection('command');signOut();}}><LogOut size={14}/> Sign out</button>}</div></header><div className="content operations">
    {demo&&section!=="command"&&section!=="telemetry"&&<div className="origin-banner simulated"><strong>{experimentalInference?"EXPERIMENTAL DEMO":"DETERMINISTIC DEMO"}</strong> Simulated session data only. {experimentalInference?"Optional scenario-only Gemini inference.":"No backend, credentials or model inference."} Reload clears session changes.</div>}
    {section==='evaluation'?<Evaluation/>:!client||!origin?<><div className="page-heading"><div><h1>{nav.label}</h1><p>Sign in to access origin-scoped records and incident workflows.</p></div></div>{access}{section==='command'&&<>{health}<div className="records"><HistoricalBenchmark/></div></>}</>:section==='command'?<Dashboard client={client} origin={origin} view="incidents" externalRevision={revision} detectedIncidentId={run?.incident_id} selection={selection} onSelectIncident={selectIncident} demo={demo} experimentalInference={experimentalInference} afterRecords={<HistoricalBenchmark/>} beforeRecords={<><div className="command-grid">{origin==='simulated'&&<ScenarioPanel client={client} revision={revision} refresh={refresh} run={run} choose={choose} inspect={inspect} topology={()=>navigate('topology')}/>}<Topology compact client={client} run={run} revision={revision} inspect={inspect} demo={demo}/></div></>}/>:section==='telemetry'?<Dashboard client={client} origin={origin} view="telemetry" externalRevision={revision} demo={demo} experimentalInference={experimentalInference}/>:section==='topology'?<><div className="page-heading"><div><h1>Service Topology</h1><p>Reference graph with evidence-derived signal states</p></div><button className="secondary" onClick={refresh}><RefreshCw size={15}/> Refresh</button></div><Topology client={client} run={run} revision={revision} inspect={inspect} demo={demo}/></>:<Audit client={client} revision={revision} refresh={refresh} inspect={inspect} simulated={origin==='simulated'}/>}
    {client&&!demo&&section==='command'&&health}
  </div></main></div>;
}
