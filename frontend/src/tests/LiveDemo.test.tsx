// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import {act,cleanup,fireEvent,render,screen,within,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {createDemoClient} from '../../demo/demoClient';
import ProductWorkspace from '../workspace/ProductWorkspace';
import scenarios from '../data/scenarios.json';
import InvestigationPanel, {type Analysis} from '../workspace/InvestigationPanel';
import {PUBLIC_DEMO_READY_MS, PUBLIC_DEMO_TIMEOUT_MS} from '../workspace/types';

const origin='https://example-inference.onrender.com', hash='fixture-hash';
const config={origin,fixtureHash:hash};
const json=(body:unknown,status=200)=>new Response(JSON.stringify(body),{status,headers:{'content-type':'application/json'}});
const ready=()=>json({status:'ready'});
const isReady=(url:string)=>url===origin+'/v1/ready';
afterEach(()=>{cleanup();vi.useRealTimers();vi.restoreAllMocks();vi.unstubAllGlobals();});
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
    expect(init.credentials).toBe('omit');
    expect(init.redirect).toBe('error');
    expect(init.referrerPolicy).toBe('no-referrer');
    expect(init.cache).toBe('no-store');
    if(isReady(url)){
      expect(init.method).toBe('GET');
      expect(init.headers).toBeUndefined();
      expect(init.body).toBeUndefined();
      return ready();
    }
    expect(url).toBe(origin+'/v1/analyze');
    expect(init.method).toBe('POST');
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
  expect(fetcher).toHaveBeenCalledTimes(2);
});

it('falls back for quota, model failure, fixture mismatch, and out-of-range citations without further calls',async()=>{
  const responses=[
    json({error:'quota_exhausted'},429),
    new Response('cold startup',{status:503}),
    json({...mockOutcome('db_timeout'),fixture_hash:'other'}),
    json({...mockOutcome('db_timeout'),result:{...mockOutcome('db_timeout').result,hypotheses:[{cause:'x',reasoning:'x',uncertainty:'high',evidence_ids:[999]}]}}),
  ];
  const fetcher=vi.fn(async(url:string)=>isReady(url)?ready():responses.shift()!);
  vi.stubGlobal('fetch',fetcher);
  const client=createDemoClient(config);
  for(let i=0;i<4;i++){
    const result=await client<Analysis>('/incidents/9/analyses',{method:'POST'});
    expect(result.inference_kind).toBe('mock');
    expect(result.provider).toBe('mock');
    expect(result.fallback_reason).toBeTruthy();
    expect(result.model).toBe('deterministic-demo-fixture');
  }
  expect(fetcher).toHaveBeenCalledTimes(8);
});

it('keeps a locally abstained response distinct from genuine model inference',async()=>{
  const fetcher=vi.fn(async(url:string)=>isReady(url)?ready():json({...mockOutcome('db_timeout'),inference_kind:'none',status:'abstained',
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
  expect(fetcher).toHaveBeenCalledTimes(2);
});


it('announces bounded cold-start waiting, blocks repeated clicks and explains quota fallback',async()=>{
  let complete!: (response:Response)=>void;
  const fetcher=vi.fn((url:string)=>isReady(url)?Promise.resolve(ready()):new Promise<Response>(resolve=>{complete=resolve;}));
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
  await waitFor(()=>expect(fetcher).toHaveBeenCalledTimes(2));
  await act(async()=>complete(json({error:'quota_exhausted'},429)));
  expect(await screen.findByText('MOCK RESPONSE · NO MODEL INFERENCE')).toBeVisible();
  expect(screen.getByText(/Deterministic mock fallback: The shared quota of 5 admissions/)).toBeVisible();
  expect(screen.queryByText(/Render Free may take about a minute/)).not.toBeInTheDocument();
  expect(screen.getByRole('button',{name:'Request Gemini analysis'})).toBeEnabled();
  expect(fetcher).toHaveBeenCalledTimes(2);
});

it.each([
  ['rate_limited',429,'at most once per minute'],
  ['busy',429,'Another live request is running'],
  ['provider_quota_exhausted',503,'Gemini free-tier quota is exhausted'],
  ['provider_timeout',503,'server deadline'],
  ['invalid_structured_output',503,'server-side validation'],
  ['disabled',503,'currently disabled'],
])('uses safe, specific fallback for %s',async(code,status,message)=>{
  const fetcher=vi.fn(async(url:string)=>isReady(url)?ready():json({error:code,details:'secret-canary'},Number(status)));
  vi.stubGlobal('fetch',fetcher);
  const result=await createDemoClient(config)<Analysis>('/incidents/9/analyses',{method:'POST'});
  expect(result.inference_kind).toBe('mock');
  expect(result.fallback_reason).toContain(message);
  expect(JSON.stringify(result)).not.toContain('secret-canary');
  expect(fetcher).toHaveBeenCalledTimes(2);
});

it('labels network errors and aborted deadlines without leaking raw exceptions or retrying',async()=>{
  const fetcher=vi.fn()
    .mockResolvedValueOnce(ready()).mockRejectedValueOnce(new TypeError('secret-canary URL'))
    .mockResolvedValueOnce(ready()).mockImplementationOnce((_url:string,init:RequestInit)=>new Promise((_resolve,reject)=>{
      init.signal!.addEventListener('abort',()=>reject(init.signal!.reason),{once:true});
    }));
  vi.stubGlobal('fetch',fetcher);
  const client=createDemoClient(config);
  const network=await client<Analysis>('/incidents/9/analyses',{method:'POST'});
  expect(network.fallback_reason).toContain('Could not connect');
  expect(network.fallback_reason).not.toContain('secret-canary');
  const controller=new AbortController();
  const pending=client<Analysis>('/incidents/9/analyses',{method:'POST',signal:controller.signal});
  await waitFor(()=>expect(fetcher).toHaveBeenCalledTimes(4));
  controller.abort(new DOMException('secret-canary','TimeoutError'));
  const timedOut=await pending;
  expect(timedOut.inference_kind).toBe('mock');
  expect(timedOut.fallback_post_sent).toBe(true);
  expect(timedOut.fallback_reason).toContain('110-second deadline');
  expect(timedOut.fallback_reason).not.toContain('secret-canary');
  expect(fetcher).toHaveBeenCalledTimes(4);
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


it('wakes through a CORS failure and a proxy 502, then sends exactly one inference POST',async()=>{
  vi.useFakeTimers();
  const fetcher=vi.fn().mockRejectedValueOnce(new TypeError('CORS network failure'))
    .mockResolvedValueOnce(new Response('no-deploy',{status:502}))
    .mockResolvedValueOnce(ready()).mockResolvedValueOnce(json(mockOutcome('db_timeout')));
  vi.stubGlobal('fetch',fetcher);
  const client=createDemoClient(config);
  const pending=client<Analysis>('/incidents/9/analyses',{method:'POST'});
  expect(fetcher).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(5_000);
  expect(fetcher).toHaveBeenCalledTimes(2);
  await vi.advanceTimersByTimeAsync(10_000);
  expect((await pending).inference_kind).toBe('model');
  expect(fetcher.mock.calls.map(([url,init])=>[url,init.method])).toEqual([
    [origin+'/v1/ready','GET'],[origin+'/v1/ready','GET'],[origin+'/v1/ready','GET'],[origin+'/v1/analyze','POST']]);
  await vi.advanceTimersByTimeAsync(PUBLIC_DEMO_TIMEOUT_MS);
  expect(fetcher).toHaveBeenCalledTimes(4);
});

it('bounds immediate readiness failures to six GETs and never reserves quota',async()=>{
  vi.useFakeTimers();
  const fetcher=vi.fn(async(_url:string)=>{throw new TypeError('secret-canary');});
  vi.stubGlobal('fetch',fetcher);
  const pending=createDemoClient(config)<Analysis>('/incidents/9/analyses',{method:'POST'});
  await vi.advanceTimersByTimeAsync(70_000);
  const result=await pending;
  expect(result.inference_kind).toBe('mock');
  expect(result.fallback_reason).toContain('did not become ready');
  expect(result.fallback_post_sent).toBe(false);
  expect(fetcher).toHaveBeenCalledTimes(6);
  expect(fetcher.mock.calls.every(([url])=>isReady(url as string))).toBe(true);
  await vi.advanceTimersByTimeAsync(110_000);
  expect(fetcher).toHaveBeenCalledTimes(6);
});

it('enforces a hard readiness deadline even when the proxy never completes GETs',async()=>{
  vi.useFakeTimers();
  vi.spyOn(AbortSignal,'timeout').mockImplementation(ms=>{
    const c=new AbortController();setTimeout(()=>c.abort(new DOMException('fixture timeout','TimeoutError')),ms);return c.signal;
  });
  const fetcher=vi.fn((_url:string,init:RequestInit)=>new Promise<Response>((_resolve,reject)=>{
    init.signal!.addEventListener('abort',()=>reject(init.signal!.reason),{once:true});
  }));
  vi.stubGlobal('fetch',fetcher);
  const pending=createDemoClient(config)<Analysis>('/incidents/9/analyses',{method:'POST'});
  await vi.advanceTimersByTimeAsync(PUBLIC_DEMO_READY_MS);
  const result=await pending;
  expect(result.fallback_post_sent).toBe(false);
  expect(result.fallback_reason).toContain('did not become ready');
  expect(fetcher.mock.calls.every(([url])=>isReady(url))).toBe(true);
  expect(fetcher.mock.calls.length).toBeLessThanOrEqual(6);
});

it.each([json({error:'disabled'},503),json({status:'unexpected'}),new Response('',{status:404})])('fails closed on non-ready response %# without POST',async response=>{
  const fetcher=vi.fn(async()=>response);
  vi.stubGlobal('fetch',fetcher);
  const result=await createDemoClient(config)<Analysis>('/incidents/9/analyses',{method:'POST'});
  expect(result.inference_kind).toBe('mock');
  expect(result.fallback_post_sent).toBe(false);
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(fetcher).toHaveBeenCalledWith(origin+'/v1/ready',expect.objectContaining({method:'GET'}));
});

it('cancels readiness in the UI without ever sending a POST or continuing to poll',async()=>{
  const fetcher=vi.fn((_url:string,init:RequestInit)=>new Promise<Response>((_resolve,reject)=>{
    init.signal!.addEventListener('abort',()=>reject(init.signal!.reason),{once:true});
  }));
  vi.stubGlobal('fetch',fetcher);
  render(<InvestigationPanel client={createDemoClient(config)} incidentId={9}/>);
  fireEvent.click(screen.getByRole('button',{name:'Open analysis'}));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Request Gemini analysis'})).toBeEnabled());
  fireEvent.click(screen.getByRole('button',{name:'Request Gemini analysis'}));
  fireEvent.click(await screen.findByRole('button',{name:'Cancel Gemini request'}));
  expect(await screen.findByText(/Deterministic mock fallback: The live request was cancelled/)).toHaveTextContent('No inference POST was sent.');
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(fetcher.mock.calls[0][1].signal?.aborted).toBe(true);
});

it('aborts readiness backoff when the caller cancels and blocks concurrent network requests',async()=>{
  vi.useFakeTimers();
  const fetcher=vi.fn(async()=>{throw new TypeError('cold start');});
  vi.stubGlobal('fetch',fetcher);
  const client=createDemoClient(config),controller=new AbortController();
  const pending=client<Analysis>('/incidents/9/analyses',{method:'POST',signal:controller.signal});
  await vi.advanceTimersByTimeAsync(0);
  const duplicate=await client<Analysis>('/incidents/9/analyses',{method:'POST'});
  expect(duplicate.fallback_post_sent).toBe(false);
  expect(duplicate.fallback_reason).toContain('Another live request');
  controller.abort();
  expect((await pending).fallback_post_sent).toBe(false);
  await vi.advanceTimersByTimeAsync(110_000);
  expect(fetcher).toHaveBeenCalledTimes(1);
});


it('closing investigation aborts the active readiness request without a POST',async()=>{
  const fetcher=vi.fn((_url:string,init:RequestInit)=>new Promise<Response>((_resolve,reject)=>{
    init.signal!.addEventListener('abort',()=>reject(init.signal!.reason),{once:true});
  }));
  vi.stubGlobal('fetch',fetcher);
  const client=createDemoClient(config);
  render(<InvestigationPanel client={client} incidentId={9}/>);
  fireEvent.click(screen.getByRole('button',{name:'Open analysis'}));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Request Gemini analysis'})).toBeEnabled());
  fireEvent.click(screen.getByRole('button',{name:'Request Gemini analysis'}));
  fireEvent.click(screen.getByRole('button',{name:'Hide analysis'}));
  expect(fetcher.mock.calls[0][1].signal?.aborted).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Open analysis'}));
  await waitFor(()=>expect(fetcher).toHaveBeenCalledTimes(1));
  expect(fetcher.mock.calls[0][0]).toBe(origin+'/v1/ready');
});
