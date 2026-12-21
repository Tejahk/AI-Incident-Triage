import type { Analysis } from '../src/workspace/InvestigationPanel';

export type InferenceConfig = { origin: string; fixtureHash: string };
type Result = NonNullable<Analysis['result']>;
type PublicOutcome = Pick<Analysis, 'inference_kind'|'status'|'result'|'evidence'|'model'|'latency_ms'|'input_tokens'|'output_tokens'|'provider_attempts'>;

const unavailable: Record<string,string> = {
  quota_exhausted: 'Daily demonstration quota reached.',
  rate_limited: 'The demonstration is rate limited. Try again later.',
  busy: 'Another demonstration request is running.',
  provider_quota_exhausted: 'Provider quota exhausted.',
  invalid_structured_output: 'Provider response failed validation.',
  disabled: 'Live inference is disabled.',
};
const invalid = () => new Error('Live response unavailable or invalid.');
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

/** Verify fixture identity and map fixture positions to this session's exact event IDs. */
export async function liveInference(config: InferenceConfig, scenario: string,
                                    events: {id:number;source:string;kind:string}[],
                                    signal?: AbortSignal|null): Promise<PublicOutcome> {
  const res=await fetch(config.origin+'/v1/analyze',{
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({scenario}),
    signal:signal??AbortSignal.timeout(25000), cache:'no-store', credentials:'omit',
    redirect:'error', referrerPolicy:'no-referrer',
  });
  if(!res.ok){
    let code:unknown;
    try {const data=await boundedJson(res);if(object(data))code=data.error;} catch { /* non-JSON cold-start response */ }
    throw new Error(typeof code==='string' && Object.hasOwn(unavailable,code) ? unavailable[code] : 'Live inference unavailable.');
  }
  const raw=await boundedJson(res);
  if(!object(raw)||raw.scenario!==scenario||raw.fixture_hash!==config.fixtureHash||
     !object(raw.result)||!Array.isArray(raw.evidence)||raw.evidence.length!==events.length||
     !count(raw.latency_ms)||!count(raw.input_tokens)||!count(raw.output_tokens)) throw invalid();
  const model=raw.inference_kind==='model';
  if(model ? raw.provider_attempts!==1 || typeof raw.model!=='string' || !/^gemini-[A-Za-z0-9._:-]{1,93}$/.test(raw.model) :
      raw.inference_kind!=='none'||raw.status!=='abstained'||raw.model!==null||raw.provider_attempts!==0) throw invalid();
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
