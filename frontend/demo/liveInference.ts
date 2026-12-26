import type { Analysis } from '../src/workspace/InvestigationPanel';
import { PUBLIC_DEMO_READY_MS, PUBLIC_DEMO_TIMEOUT_MS } from '../src/workspace/types';

export type InferenceConfig = { origin: string; fixtureHash: string };
type Result = NonNullable<Analysis['result']>;
type PublicOutcome = Pick<Analysis, 'inference_kind'|'status'|'result'|'evidence'|'model'|'latency_ms'|'input_tokens'|'output_tokens'|'provider_attempts'>;

const messages = {
  quota_exhausted: 'The shared quota of 5 admissions per rolling 24 hours is exhausted.',
  rate_limited: 'A live admission is allowed at most once per minute. Please wait before requesting again.',
  busy: 'Another live request is running. Please try again later.',
  provider_quota_exhausted: 'Gemini free-tier quota is exhausted.',
  invalid_structured_output: 'The model response failed server-side validation.',
  provider_timeout: 'Gemini did not respond within the server deadline.',
  provider_unavailable: 'Gemini is temporarily unavailable.',
  unavailable: 'The live service is unavailable. It may still be waking up.',
  disabled: 'Live inference is currently disabled.',
  request_timeout: 'The live request reached its 110-second deadline, including Render wake-up time.',
  cancelled: 'The live request was cancelled.',
  network_error: 'Could not connect to the live service. Check connectivity or try again later.',
  readiness_timeout: 'The live service did not become ready within the bounded wake-up checks.',
  readiness_unavailable: 'The live service readiness check was rejected or returned an invalid response.',
  invalid_response: 'The live response did not match the validated scenario contract.',
} as const;
type FailureCode = keyof typeof messages;
export class LiveInferenceError extends Error {
  constructor(code: FailureCode, readonly postSent = true) { super(messages[code]); this.name = 'LiveInferenceError'; }
}
const invalid = () => new LiveInferenceError('invalid_response');
const aborted = (signal: AbortSignal, postSent = true) => new LiveInferenceError(signal.reason?.name === 'TimeoutError' ? 'request_timeout' : 'cancelled', postSent);
const object = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value);
const shortText = (value:unknown): value is string => typeof value==='string' && value.length>0 && value.length<=600;
const count = (value:unknown): value is number|null => value===null || (Number.isSafeInteger(value) && Number(value)>=0);
async function boundedJson(response:Response):Promise<unknown>{
  if(!response.headers.get('content-type')?.startsWith('application/json')||!response.body) throw invalid();
  const reader=response.body.getReader();
  const decoder=new TextDecoder('utf-8',{fatal:true});
  let bytes=0,text='';
  try {
    for(;;){
      const {done,value}=await reader.read();
      if(done)break;
      bytes+=value.byteLength;
      if(bytes>65536)throw invalid();
      text+=decoder.decode(value,{stream:true});
    }
    return JSON.parse(text+decoder.decode());
  } finally {await reader.cancel().catch(()=>{});reader.releaseLock();}
}

// At most six user-scoped, non-consuming GETs. No polling is scheduled
// outside the request, and no automatic inference POST retry is possible.
const READY_DELAYS_MS = [5_000, 10_000, 15_000, 20_000, 20_000] as const;
const READY_ATTEMPT_MS = 20_000;
const fetchPolicy = {cache:'no-store', credentials:'omit', redirect:'error', referrerPolicy:'no-referrer'} as const;

function delay(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(signal.reason); return; }
    const onAbort = () => { clearTimeout(timer); signal.removeEventListener('abort', onAbort); reject(signal.reason); };
    const timer = setTimeout(() => { signal.removeEventListener('abort', onAbort); resolve(); }, ms);
    signal.addEventListener('abort', onAbort, {once:true});
  });
}

/** Simple CORS GET wakes the host before the first inference preflight. */
async function waitForReadiness(config: InferenceConfig, requestSignal: AbortSignal): Promise<void> {
  const readySignal = AbortSignal.any([requestSignal, AbortSignal.timeout(PUBLIC_DEMO_READY_MS)]);
  const stopped = () => requestSignal.aborted ? aborted(requestSignal, false) : new LiveInferenceError('readiness_timeout', false);
  for (let attempt = 0; attempt <= READY_DELAYS_MS.length; attempt++) {
    if (readySignal.aborted) throw stopped();
    let res: Response | undefined;
    const attemptSignal = AbortSignal.any([readySignal, AbortSignal.timeout(READY_ATTEMPT_MS)]);
    try {
      // No author-supplied headers or body, so no CORS preflight is needed.
      res = await fetch(config.origin+'/v1/ready', {method:'GET', signal:attemptSignal, ...fetchPolicy});
    } catch {
      // A sleeping Render proxy may return 502 without CORS, which fetch
      // reports as a network failure. Retry only this quota-free GET.
      if (readySignal.aborted) throw stopped();
    }
    if (readySignal.aborted) throw stopped();
    if (res) {
      if (res.status === 200 || res.status === 503) {
        let data: unknown;
        try { data = await boundedJson(res); } catch { /* proxy response or interrupted body */ }
        if (readySignal.aborted) throw stopped();
        if (!attemptSignal.aborted && res.status === 200) {
          if (object(data) && data.status === 'ready' && Object.keys(data).length === 1) return;
          throw new LiveInferenceError('readiness_unavailable', false);
        }
        if (res.status === 503 && object(data) && data.error === 'disabled') throw new LiveInferenceError('disabled', false);
      } else {
        await res.body?.cancel().catch(()=>{});
        if (![408, 502, 504].includes(res.status)) throw new LiveInferenceError('readiness_unavailable', false);
      }
    }
    if (attempt < READY_DELAYS_MS.length) {
      try { await delay(READY_DELAYS_MS[attempt], readySignal); } catch { throw stopped(); }
    }
  }
  throw stopped();
}

/** Verify fixture identity and map fixture positions to this session's exact event IDs. */
export async function liveInference(config: InferenceConfig, scenario: string,
                                    events: {id:number;source:string;kind:string}[],
                                    signal?: AbortSignal|null): Promise<PublicOutcome> {
  // Allow a free-host cold start without unbounded waiting or automatic retry.
  const deadline=AbortSignal.timeout(PUBLIC_DEMO_TIMEOUT_MS);
  const requestSignal=signal?AbortSignal.any([signal,deadline]):deadline;
  await waitForReadiness(config, requestSignal);
  if (requestSignal.aborted) throw aborted(requestSignal, false);
  let res:Response;
  try {
    res=await fetch(config.origin+'/v1/analyze',{
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({scenario}),
      signal:requestSignal, ...fetchPolicy,
    });
  } catch {
    throw requestSignal.aborted?aborted(requestSignal):new LiveInferenceError('network_error');
  }
  if(!res.ok){
    let code:unknown;
    try {const data=await boundedJson(res);if(object(data))code=data.error;}
    catch {if(requestSignal.aborted)throw aborted(requestSignal);}
    // Never surface arbitrary response bodies, URLs or provider error text.
    throw new LiveInferenceError(typeof code==='string' && Object.hasOwn(messages,code)?code as FailureCode:res.status===429?'rate_limited':'unavailable');
  }
  let raw:unknown;
  try {raw=await boundedJson(res);}
  catch {throw requestSignal.aborted?aborted(requestSignal):invalid();}
  if(!object(raw)||raw.scenario!==scenario||raw.fixture_hash!==config.fixtureHash||
     !object(raw.result)||!Array.isArray(raw.evidence)||raw.evidence.length!==events.length||
     !count(raw.latency_ms)||!count(raw.input_tokens)||!count(raw.output_tokens)) throw invalid();
  const model=raw.inference_kind==='model';
  if(model ? raw.provider_attempts!==1 || typeof raw.model!=='string' || !/^gemini-[A-Za-z0-9._:-]{1,93}$/.test(raw.model) :
      raw.inference_kind!=='none'||raw.status!=='abstained'||raw.model!==null||raw.provider_attempts!==0||raw.input_tokens!==null||raw.output_tokens!==null) throw invalid();
  const aliases=new Map<string,string>();
  const evidence=raw.evidence.map((e,index)=>{
    const source=events[index];
    if(!aliases.has(source.source)) aliases.set(source.source,'service-'+(aliases.size+1));
    if(!object(e)||e.event_id!==index+1||e.kind!==source.kind||e.service!==aliases.get(source.source)) throw invalid();
    return {event_id:source.id,service:e.service as string,kind:source.kind};
  });
  const ids=(value:unknown):number[]=>{
    if(!Array.isArray(value)||value.length===0||value.length>events.length||
       new Set(value).size!==value.length||value.some(id=>!Number.isInteger(id)||id<1||id>events.length)) throw invalid();
    return value.map(id=>events[id-1].id);
  };
  const r=raw.result;
  if(!shortText(r.uncertainty)||!Array.isArray(r.hypotheses)||!Array.isArray(r.recommendations)||
     r.hypotheses.length>3||r.recommendations.length>4) throw invalid();
  if(r.decision==='abstained' ? raw.status!=='abstained'||r.hypotheses.length!==0||r.recommendations.length!==0 :
     r.decision!=='analyzed'||raw.status!=='completed'||!model||!r.hypotheses.length||!r.recommendations.length) throw invalid();
  const result:Result={
    decision:r.decision as string,uncertainty:r.uncertainty,
    hypotheses:r.hypotheses.map(h=>{
      if(!object(h)||!shortText(h.cause)||!shortText(h.reasoning)||h.uncertainty!=='high') throw invalid();
      return {cause:h.cause,reasoning:h.reasoning,uncertainty:h.uncertainty,evidence_ids:ids(h.evidence_ids)};
    }),
    recommendations:r.recommendations.map(rec=>{
      if(!object(rec)||!shortText(rec.action)||!shortText(rec.rationale)) throw invalid();
      return {action:rec.action,rationale:rec.rationale,evidence_ids:ids(rec.evidence_ids)};
    })
  };
  return {inference_kind:model?'model':'none',status:raw.status as string,result,evidence,
    model:model?raw.model as string:null,latency_ms:raw.latency_ms,input_tokens:raw.input_tokens,
    output_tokens:raw.output_tokens,provider_attempts:model?1:0};
}
