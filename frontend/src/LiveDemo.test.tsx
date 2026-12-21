// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import {act,cleanup,fireEvent,render,screen,within,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {createDemoClient} from '../demo/demoClient';
import ProductWorkspace from './workspace/ProductWorkspace';
import scenarios from './data/scenarios.json';
import InvestigationPanel, {type Analysis} from './workspace/InvestigationPanel';
import {PUBLIC_DEMO_TIMEOUT_MS} from './workspace/types';

const origin='https://example-inference.onrender.com', hash='fixture-hash';
const config={origin,fixtureHash:hash};
const json=(body:unknown,status=200)=>new Response(JSON.stringify(body),{status,headers:{'content-type':'application/json'}});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals();});
function mockOutcome(scenario:keyof typeof scenarios){
  const aliases=new Map<string,string>();
  const evidence=scenarios[scenario].events.map((event,index)=>{
    if(!aliases.has(event.source))aliases.set(event.source,'service-'+(aliases.size+1));
    return {event_id:index+1,service:aliases.get(event.source),kind:event.kind};
  });
  // Model-shaped network fixture, not actual provider inference.
  return {scenario,fixture_hash:hash,inference_kind:'model',status:'completed',model:'gemini-test-fixture',
    latency_ms:123,input_tokens:10,output_tokens:20,provider_attempts:1,evidence,
    result:{decision:'analyzed',uncertainty:'Fixture uncertainty',hypotheses:[{cause:'Possible diagnostic lead',
      reasoning:'Check simulated observations',uncertainty:'high',evidence_ids:[1,2]}],
      recommendations:[{action:'Inspect observations',rationale:'Verify independently',evidence_ids:[2]}]}};
}
it('sends only a scenario, maps fixture citations onto a replayed incident, and preserves human review',async()=>{
  const fetcher=vi.fn(async (url:string,init:RequestInit)=>{
    expect(url).toBe(origin+'/v1/analyze');
    expect(init.credentials).toBe('omit');
    expect(init.redirect).toBe('error');
    expect(init.referrerPolicy).toBe('no-referrer');
    expect(init.cache).toBe('no-store');
    expect(init.headers).toEqual({'Content-Type':'application/json'});
    expect(JSON.parse(init.body as string)).toEqual({scenario:'memory_pressure'});
    return json(mockOutcome('memory_pressure'));
  });
  vi.stubGlobal('fetch',fetcher);
  vi.spyOn(window,'scrollTo').mockImplementation(()=>{});
  const client=createDemoClient(config);
  const run=await client<{incident_id:number}>('/simulate',{method:'POST',body:JSON.stringify({action:'start',scenario:'memory_pressure',request_id:'new-run'})});
  render(<ProductWorkspace client={client} origin="simulated" demo experimentalInference/>);
  expect(fetcher).not.toHaveBeenCalled();
  fireEvent.click(await screen.findByRole('button',{name:'#'+run.incident_id+' Memory pressure'}));
  fireEvent.click(await screen.findByRole('button',{name:'Open analysis'}));
  fireEvent.click(await screen.findByRole('button',{name:'Request Gemini analysis'}));
  await screen.findByText('GENUINE GEMINI INFERENCE · UNVERIFIED HYPOTHESES');
  expect(screen.getByText('gemini-test-fixture')).toBeVisible();
  expect(screen.getByText('123 ms')).toBeVisible();
  const timeline=await client<{items:{event_pk:number}[]}>('/incidents/'+run.incident_id+'/timeline?limit=100');
  const eventId=timeline.items.at(-1)!.event_pk;
  expect(eventId).not.toBe(1);
  fireEvent.click(screen.getByRole('button',{name:new RegExp('^Event #'+eventId+' ·')}));
  const region=await screen.findByRole('region',{name:'Cited evidence event #'+eventId});
  expect((await within(region).findByText('Telemetry evidence')).closest('details')).toHaveAttribute('open');
  expect(region).toHaveFocus();
  // Recommendation citations must resolve the exact second fixture event.
  const recommendationId=timeline.items.at(-2)!.event_pk;
  const citations=screen.getAllByRole('button',{name:new RegExp('^Event #'+recommendationId+' ·')});
  fireEvent.click(citations.at(-1)!);
  expect(await screen.findByRole('region',{name:'Cited evidence event #'+recommendationId})).toHaveFocus();
  fireEvent.change(screen.getByLabelText('Review notes'),{target:{value:'Verified simulated record'}});
  fireEvent.click(screen.getByRole('button',{name:'Accept analysis review'}));
  await screen.findByText('Verified simulated record',{exact:false});
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it('falls back for quota, model failure, fixture mismatch, and out-of-range citations without further calls',async()=>{
  const responses=[
    json({error:'quota_exhausted'},429),
    new Response('cold startup',{status:503}),
    json({...mockOutcome('db_timeout'),fixture_hash:'other'}),
    json({...mockOutcome('db_timeout'),result:{...mockOutcome('db_timeout').result,hypotheses:[{cause:'x',reasoning:'x',uncertainty:'high',evidence_ids:[999]}]}}),
  ];
  const fetcher=vi.fn(async()=>responses.shift()!);
  vi.stubGlobal('fetch',fetcher);
  const client=createDemoClient(config);
  for(let i=0;i<4;i++){
    const result=await client<Analysis>('/incidents/9/analyses',{method:'POST'});
    expect(result.inference_kind).toBe('mock');
    expect(result.provider).toBe('mock');
    expect(result.fallback_reason).toBeTruthy();
    expect(result.model).toBe('deterministic-demo-fixture');
  }
  expect(fetcher).toHaveBeenCalledTimes(4);
});

it('keeps a locally abstained response distinct from genuine model inference',async()=>{
  const fetcher=vi.fn(async()=>json({...mockOutcome('db_timeout'),inference_kind:'none',status:'abstained',
    model:null,provider_attempts:0,input_tokens:null,output_tokens:null,result:{decision:'abstained',uncertainty:'Insufficient evidence',hypotheses:[],recommendations:[]}}));
  vi.stubGlobal('fetch',fetcher);
  const client=createDemoClient(config);
  const row=await client<Analysis>('/incidents/9/analyses',{method:'POST'});
  expect(row.inference_kind).toBe('none');
  expect(row.status).toBe('abstained');
  expect(row.fallback_reason).toBeUndefined();
  render(<InvestigationPanel client={client} incidentId={9}/>);
  fireEvent.click(screen.getByRole('button',{name:'Open analysis'}));
  expect(await screen.findByText('LOCAL ABSTENTION · NO MODEL INFERENCE')).toBeVisible();
  expect(screen.getByText('Not invoked')).toBeVisible();
  expect(screen.queryByText('Ranked root-cause hypotheses')).not.toBeInTheDocument();
  expect(fetcher).toHaveBeenCalledTimes(1);
});


it('announces bounded cold-start waiting, blocks repeated clicks and explains quota fallback',async()=>{
  let complete!: (response:Response)=>void;
  const fetcher=vi.fn(()=>new Promise<Response>(resolve=>{complete=resolve;}));
  vi.stubGlobal('fetch',fetcher);
  const deadline=vi.spyOn(AbortSignal,'timeout');
  render(<InvestigationPanel client={createDemoClient(config)} incidentId={9}/>);
  fireEvent.click(screen.getByRole('button',{name:'Open analysis'}));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Request Gemini analysis'})).toBeEnabled());
  expect(fetcher).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'Request Gemini analysis'}));
  const loading=screen.getByRole('button',{name:'Requesting Gemini…'});
  expect(loading).toBeDisabled();
  expect(loading).toHaveAttribute('aria-busy','true');
  expect(screen.getByText(/Render Free may take about a minute/)).toHaveAttribute('role','status');
  expect(deadline).toHaveBeenCalledWith(PUBLIC_DEMO_TIMEOUT_MS);
  fireEvent.click(loading);
  expect(fetcher).toHaveBeenCalledTimes(1);
  await act(async()=>complete(json({error:'quota_exhausted'},429)));
  expect(await screen.findByText('MOCK RESPONSE · NO MODEL INFERENCE')).toBeVisible();
  expect(screen.getByText(/Deterministic mock fallback: The shared quota of 5 admissions/)).toBeVisible();
  expect(screen.queryByText(/Render Free may take about a minute/)).not.toBeInTheDocument();
  expect(screen.getByRole('button',{name:'Request Gemini analysis'})).toBeEnabled();
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it.each([
  ['rate_limited',429,'at most once per minute'],
  ['busy',429,'Another live request is running'],
  ['provider_quota_exhausted',503,'Gemini free-tier quota is exhausted'],
  ['provider_timeout',503,'server deadline'],
  ['invalid_structured_output',503,'server-side validation'],
  ['disabled',503,'currently disabled'],
])('uses safe, specific fallback for %s',async(code,status,message)=>{
  const fetcher=vi.fn(async()=>json({error:code,details:'secret-canary'},Number(status)));
  vi.stubGlobal('fetch',fetcher);
  const result=await createDemoClient(config)<Analysis>('/incidents/9/analyses',{method:'POST'});
  expect(result.inference_kind).toBe('mock');
  expect(result.fallback_reason).toContain(message);
  expect(JSON.stringify(result)).not.toContain('secret-canary');
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it('labels network errors and aborted deadlines without leaking raw exceptions or retrying',async()=>{
  const fetcher=vi.fn().mockRejectedValueOnce(new TypeError('secret-canary URL'))
    .mockImplementationOnce((_url:string,init:RequestInit)=>new Promise((_resolve,reject)=>{
      init.signal!.addEventListener('abort',()=>reject(init.signal!.reason),{once:true});
    }));
  vi.stubGlobal('fetch',fetcher);
  const client=createDemoClient(config);
  const network=await client<Analysis>('/incidents/9/analyses',{method:'POST'});
  expect(network.fallback_reason).toContain('Could not connect');
  expect(network.fallback_reason).not.toContain('secret-canary');
  const controller=new AbortController();
  const pending=client<Analysis>('/incidents/9/analyses',{method:'POST',signal:controller.signal});
  controller.abort(new DOMException('secret-canary','TimeoutError'));
  const timedOut=await pending;
  expect(timedOut.inference_kind).toBe('mock');
  expect(timedOut.fallback_reason).toContain('110-second deadline');
  expect(timedOut.fallback_reason).not.toContain('secret-canary');
  expect(fetcher).toHaveBeenCalledTimes(2);
});

it('keeps offline analysis and all session interactions network-free',async()=>{
  const fetcher=vi.fn(()=>{throw new Error('offline network attempt');});
  vi.stubGlobal('fetch',fetcher);
  const client=createDemoClient();
  const result=await client<Analysis>('/incidents/9/analyses',{method:'POST'});
  expect(result.inference_kind).toBe('mock');
  expect(result.fallback_reason).toBeUndefined();
  expect(fetcher).not.toHaveBeenCalled();
});
