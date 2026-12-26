// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { act, cleanup, fireEvent, render, screen, within, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import ProductWorkspace from '../workspace/ProductWorkspace';
import { createDemoClient } from '../../demo/demoClient';
import { signalState } from '../workspace/Topology';
import type { OpsClient, Run } from '../workspace/types';
import { Dashboard } from '../workspace/Records';
import type { Page, Event, Incident } from '../workspace/Records';

afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals();});
it('starts, idempotently retries, replays and resets only a selected demo run',async()=>{
  const client=createDemoClient();
  const post=(body:unknown)=>client<Run>('/simulate',{method:'POST',body:JSON.stringify(body)});
  const run=await post({action:'start',scenario:'memory_pressure',request_id:'run-2'});
  expect(await post({action:'start',scenario:'memory_pressure',request_id:'run-2'})).toEqual(run);
  const replay=await post({action:'replay',run_id:run.id,request_id:'run-3'});
  expect(replay.trace_id).not.toBe(run.trace_id);
  const reset=await post({action:'reset',run_id:run.id});
  expect(reset.reset_at).toBeTruthy();
  const {items}=await client<{items:Run[]}>('/simulations');
  expect(items.find(r=>r.id===replay.id)?.reset_at).toBeNull();
  const rows=await client<Page<Event>>('/telemetry?limit=100&trace_id='+run.trace_id);
  expect(rows.items).toHaveLength(7);
  expect(signalState(rows.items.filter(e=>e.source==='worker'))).toBe('failed');
  expect(signalState(rows.items.filter(e=>e.source==='api-gateway'))).toBe('degraded');
  expect(signalState(rows.items.filter(e=>e.source==='postgres-primary'))).toBe('healthy');
  expect(signalState([])).toBe('unknown');
});
it('uses the same command center, topology, evaluation, and human review locally without fetch',async()=>{
  vi.spyOn(window,"scrollTo").mockImplementation(()=>{});
  const fetcher=vi.fn();vi.stubGlobal('fetch',fetcher);
  render(<ProductWorkspace client={createDemoClient()} origin="simulated" demo/>);
  expect(await screen.findByText('DETERMINISTIC DEMO')).toBeVisible();
  fireEvent.change(screen.getByLabelText('Scenario'),{target:{value:'service_cascade'}});
  fireEvent.click(screen.getByRole('button',{name:'Start scenario'}));
  await screen.findByRole('button',{name:/Cascading service failure/});
  fireEvent.click(screen.getByRole('button',{name:'View topology'}));
  const graph=await screen.findByRole('button',{name:/Auth Service/});
  fireEvent.click(graph);
  expect(graph).toHaveAttribute('aria-pressed','true');
  fireEvent.click(screen.getByRole('button',{name:'Zoom in'}));
  fireEvent.click(screen.getByRole('button',{name:'Zoom out'}));
  fireEvent.click(screen.getByRole('button',{name:'Reset graph view'}));
  fireEvent.click(await screen.findByRole('button',{name:/Open linked incident/}));
  fireEvent.click(await screen.findByRole('button',{name:'Open analysis'}));
  fireEvent.click(await screen.findByRole('button',{name:'Request analysis'}));
  expect(await screen.findByText('MOCK RESPONSE · NO MODEL INFERENCE')).toBeVisible();
  fireEvent.change(screen.getByLabelText('Review notes'),{target:{value:'Demo only, verified evidence.'}});
  fireEvent.click(screen.getByRole('button',{name:'Accept analysis review'}));
  await screen.findByText('Demo only, verified evidence.',{exact:false});
  fireEvent.click(screen.getByRole('button',{name:'Audit History'}));
  expect(await screen.findByText('analysis accepted')).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'AI Evaluation & Benchmarks'}));
  expect(await screen.findByText('10/10')).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'Deterministic mock'}));
  fireEvent.change(screen.getByLabelText('Evaluation case'),{target:{value:'ambiguous-traces'}});
  expect(await screen.findByText('After · abstained')).toBeVisible();
  expect(fetcher).not.toHaveBeenCalled();
});
it('real origin never requests simulation or exposes simulator controls',async()=>{
  const calls:string[]=[];
  const client=async<T,>(path:string):Promise<T>=>{calls.push(path);return {items:[],next_cursor:null,incidents:{open:0,in_progress:0,resolved:0,critical_active:0},telemetry_last_24h:{},detection:{pending:0,dead:0}} as T;};
  render(<ProductWorkspace client={client} origin="real"/>);
  await screen.findByText('REAL DATA');
  expect(screen.queryByRole('button',{name:'Start scenario'})).toBeNull();
  expect(calls.every(x=>!x.includes('simulat'))).toBe(true);
});

it('bounds actual authenticated browser operations and skips canceled queued reads',async()=>{
  const {boundedClient}=await import('../api/operationsApi');
  let active=0,peak=0;
  const completions:(()=>void)[]=[];
  const fetcher=vi.fn(async()=>{
    active++;peak=Math.max(peak,active);
    await new Promise<void>(resolve=>completions.push(resolve));
    active--;
    return {ok:true,json:async()=>({})};
  });
  vi.stubGlobal('fetch',fetcher);
  const client=boundedClient('fixture');
  const first=client('/summary'),second=client('/incidents');
  const controller=new AbortController();
  const third=client('/telemetry',{signal:controller.signal}).catch(()=>null);
  const fourth=client('/audit');
  controller.abort();
  expect(fetcher).toHaveBeenCalledTimes(2);
  completions.shift()!();completions.shift()!();
  await Promise.all([first,second,third]);
  await vi.waitFor(()=>expect(fetcher).toHaveBeenCalledTimes(3));
  completions.shift()!();await fourth;
  expect(peak).toBe(2);
});

it('opens the reported incident and refocuses it on repeated simulator and topology links',async()=>{
  vi.spyOn(window,'scrollTo').mockImplementation(()=>{});
  const client=createDemoClient();
  for(const [index,scenario] of ['db_timeout','memory_pressure','service_cascade'].entries()){
    await client('/simulate',{method:'POST',body:JSON.stringify({action:'start',scenario,request_id:'navigation-'+index})});
  }
  const {items:[run]}=await client<{items:Run[]}>('/simulations');
  expect(run.incident_id).toBe(57);
  render(<ProductWorkspace client={client} origin="simulated" demo/>);
  const view=await screen.findByRole('button',{name:'View incident'});
  fireEvent.click(view);
  const panel=await screen.findByRole('region',{name:'Incident detail'});
  expect(panel).toHaveFocus();
  expect(await screen.findByRole('heading',{name:'Incident #57'})).toBeVisible();
  await screen.findByText('7 evidence records · 4 services');
  view.focus();
  fireEvent.click(view);
  expect(panel).toHaveFocus();
  const link=await screen.findByRole('button',{name:'Open linked incident #57'});
  link.focus();
  fireEvent.click(link);
  expect(panel).toHaveFocus();
});


it('refreshes the register when delayed detection supplies the incident ID',async()=>{
  const demo=createDemoClient();
  const stale=await demo<Page<Incident>>('/incidents?limit=25');
  let staleNextRegister=false;
  let servedStale=false;
  let created:Run|null=null;
  const client:OpsClient=async<T,>(path:string,init?:RequestInit):Promise<T>=>{
    if(path==='/simulate'&&init?.method==='POST'){
      created=await demo<Run>(path,init);
      staleNextRegister=true;
      // Model asynchronous backend admission followed by detection.
      return {...created,incident_id:null,job_state:'pending'} as T;
    }
    if(path==='/incidents?limit=25'&&staleNextRegister){
      staleNextRegister=false;servedStale=true;return stale as T;
    }
    return demo<T>(path,init);
  };
  render(<ProductWorkspace client={client} origin="simulated"/>);
  await screen.findByRole('button',{name:'#9 Database timeout'});
  fireEvent.change(screen.getByLabelText('Scenario'),{target:{value:'memory_pressure'}});
  fireEvent.click(screen.getByRole('button',{name:'Start scenario'}));
  await screen.findByRole('button',{name:'#25 Memory pressure'});
  expect(servedStale).toBe(true);
  expect(created).not.toBeNull();
  fireEvent.click(await screen.findByRole('button',{name:'View incident'}));
  const detail=await screen.findByRole('region',{name:'Incident detail'});
  expect(within(detail).getByRole('heading',{name:'Incident #25'})).toBeVisible();
  expect(await within(detail).findByRole('heading',{name:'Memory pressure'})).toBeVisible();
});

it('opens by exact ID outside the current page and filters without changing the register query',async()=>{
  const demo=createDemoClient();
  for(const [index,scenario] of ['db_timeout','memory_pressure','service_cascade'].entries()){
    await demo('/simulate',{method:'POST',body:JSON.stringify({action:'start',scenario,request_id:'pagination-'+index})});
  }
  const calls:string[]=[];
  let releaseRuns!:()=>void;
  const runsGate=new Promise<void>(resolve=>{releaseRuns=resolve;});
  let releaseRefresh!:()=>void;
  const refreshGate=new Promise<void>(resolve=>{releaseRefresh=resolve;});
  let firstPageReads=0;
  const refreshSignals:AbortSignal[]=[];
  const client:OpsClient=async<T,>(path:string,init?:RequestInit)=>{
    calls.push(path);
    // Use one item per page to exercise a real cursor without many test runs.
    const data=await demo<T>(path.replace('/incidents?limit=25','/incidents?limit=1'),init);
    if(path==='/simulations') await runsGate;
    if(path==='/incidents?limit=25' && ++firstPageReads===2){
      // The detected run ID triggers a same-query refresh after page one renders.
      if(init?.signal)refreshSignals.push(init.signal);
      await refreshGate; // intentionally return even if canceled
    }
    return data;
  };
  render(<ProductWorkspace client={client} origin="simulated" demo/>);
  await screen.findByRole('button',{name:'#57 Cascading service failure'});
  expect(screen.getByRole('button',{name:'Next page'})).toBeEnabled();
  await act(async()=>{releaseRuns();});
  await screen.findByRole('button',{name:'View incident'});
  await waitFor(()=>expect(firstPageReads).toBe(2));
  // This exact overlap disabled the button in CI. The current page and its
  // cursor must remain usable while the same query is being refreshed.
  expect(await screen.findByText('Refreshing incident register…')).toBeVisible();
  expect(screen.getByRole('button',{name:'Next page'})).toBeEnabled();
  fireEvent.click(screen.getByRole('button',{name:'Next page'}));
  expect(screen.queryByRole('button',{name:'#57 Cascading service failure'})).toBeNull();
  await screen.findByRole('button',{name:'#41 Memory pressure'});
  expect(refreshSignals[0]?.aborted).toBe(true);
  await act(async()=>{releaseRefresh();});
  expect(screen.getByRole('button',{name:'#41 Memory pressure'})).toBeVisible();
  expect(screen.queryByRole('button',{name:'#57 Cascading service failure'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'View incident'}));
  const detail=await screen.findByRole('region',{name:'Incident detail'});
  expect(await within(detail).findByRole('heading',{name:'Cascading service failure'})).toBeVisible();
  expect(detail).toHaveFocus();
  await screen.findByText('Incident #57 is outside the current register page or filters.',{exact:false});
  expect(screen.queryByRole('button',{name:'#57 Cascading service failure'})).toBeNull();
  expect(calls).toContain('/incidents/57');
  expect(calls).toContain('/incidents?limit=25&before=57');
  // Search still works and deliberately excludes the selected open incident.
  fireEvent.change(screen.getByLabelText('Status'),{target:{value:'resolved'}});
  fireEvent.click(screen.getByRole('button',{name:'Search'}));
  expect(screen.queryByRole('button',{name:'#41 Memory pressure'})).toBeNull();
  await screen.findByText('No matching records.');
  fireEvent.click(screen.getByRole('button',{name:'View incident'}));
  const filteredDetail=await screen.findByRole('region',{name:'Incident detail'});
  expect(await within(filteredDetail).findByRole('heading',{name:'Cascading service failure'})).toBeVisible();
  await screen.findByText('Incident #57 is outside the current register page or filters.',{exact:false});
  expect(calls).toContain('/incidents?limit=25&status=resolved');
  const returnButton=screen.getByRole('button',{name:'Return to incident #57'});
  returnButton.focus();fireEvent.click(returnButton);
  expect(filteredDetail).toHaveFocus();
});

it('ignores a late detail response after switching to another run incident',async()=>{
  const demo=createDemoClient();
  const next=await demo<Run>('/simulate',{method:'POST',body:JSON.stringify({action:'start',scenario:'memory_pressure',request_id:'late-detail'})});
  let release!:()=>void;
  let requested=false;
  const client:OpsClient=async<T,>(path:string,init?:RequestInit)=>{
    if(path==='/incidents/'+next.incident_id){
      const result=await demo<T>(path,init);
      requested=true;
      await new Promise<void>(resolve=>{release=resolve;});
      return result; // model an old response arriving after navigation
    }
    return demo<T>(path,init);
  };
  render(<ProductWorkspace client={client} origin="simulated" demo/>);
  fireEvent.click(await screen.findByRole('button',{name:'View incident'}));
  await waitFor(()=>expect(requested).toBe(true));
  fireEvent.change(screen.getByLabelText('Recent runs'),{target:{value:'00000000-0000-4000-8000-000000000001'}});
  fireEvent.click(screen.getByRole('button',{name:'View incident'}));
  const detail=await screen.findByRole('region',{name:'Incident detail'});
  expect(await within(detail).findByRole('heading',{name:'Database timeout'})).toBeVisible();
  release();
  await waitFor(()=>expect(within(detail).getByRole('heading',{name:'Incident #9'})).toBeVisible());
  expect(within(detail).queryByRole('heading',{name:'Memory pressure'})).toBeNull();
});


it('never retains an incident page across authenticated client changes or accepts an old response',async()=>{
  const demo=createDemoClient();
  let releaseOld!:()=>void;
  const oldGate=new Promise<void>(resolve=>{releaseOld=resolve;});
  let oldReads=0;
  const oldSignals:AbortSignal[]=[];
  const first:OpsClient=async<T,>(path:string,init?:RequestInit)=>{
    const data=await demo<T>(path,init);
    if(path==='/incidents?limit=25' && ++oldReads===2){
      if(init?.signal)oldSignals.push(init.signal);
      await oldGate;
    }
    return data;
  };
  let releaseNew!:()=>void;
  const newGate=new Promise<void>(resolve=>{releaseNew=resolve;});
  const second:OpsClient=async<T,>(path:string)=>{
    if(path.startsWith('/incidents?')){
      await newGate;
      return {items:[],next_cursor:null} as T;
    }
    return {incidents:{open:0,in_progress:0,resolved:0,critical_active:0},telemetry_last_24h:{},detection:{pending:0,dead:0}} as T;
  };
  const {rerender}=render(<Dashboard client={first} origin="simulated" view="incidents"/>);
  await screen.findByRole('button',{name:'#9 Database timeout'});
  fireEvent.click(screen.getByRole('button',{name:'Refresh'}));
  await screen.findByText('Refreshing incident register…');
  expect(screen.getByRole('button',{name:'#9 Database timeout'})).toBeVisible();
  await waitFor(()=>expect(oldReads).toBe(2));
  rerender(<Dashboard client={second} origin="real" view="incidents"/>);
  expect(screen.queryByRole('button',{name:'#9 Database timeout'})).toBeNull();
  expect(screen.getByText('Loading records…')).toBeVisible();
  expect(oldSignals[0]?.aborted).toBe(true);
  await act(async()=>{releaseNew();});
  await screen.findByText('No matching records.');
  await act(async()=>{releaseOld();});
  expect(screen.queryByRole('button',{name:'#9 Database timeout'})).toBeNull();
  expect(screen.getByText('No matching records.')).toBeVisible();
});
