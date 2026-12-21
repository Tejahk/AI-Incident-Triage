/** Local simulation; optional explicit scenario-only inference, never operator API access. */
import scenarios from '../src/data/scenarios.json';
import type { OpsClient, Run } from '../src/workspace/types';
import type { Event, Incident, Timeline } from '../src/workspace/Records';
import type { Analysis } from '../src/workspace/InvestigationPanel';
import {liveInference, type InferenceConfig} from './liveInference';

export function createDemoClient(inference?: InferenceConfig): OpsClient {
  let inferenceBusy=false;
  let seq=0;
  const runs:Run[]=[];
  const events:(Event & {trace_id:string})[]=[];
  const incidents:Incident[]=[];
  const timelines=new Map<number,Timeline[]>();
  const analyses=new Map<number,Analysis[]>();
  const reviews:{id:string;incident_id:number;action:string;actor:string;recorded_at:string;details:unknown}[]=[];
  const now=()=>new Date().toISOString();
  const fail=(msg:string):never=>{throw new Error(msg);};
  function append(id:number,action:string,details:unknown,event?:Event) {
    timelines.get(id)!.unshift({id:++seq,action,actor:event?'demo-detector':'demo-operator',recorded_at:now(),details,event_pk:event?.id??null,source:event?.source??null,kind:event?.kind??null,observed_at:event?.observed_at??null,payload:event?.payload??null});
  }
  function generate(scenario:keyof typeof scenarios,id:string,replay_of:string|null):Run {
    const old=runs.find(r=>r.id===id);
    if(old){if(old.scenario!==scenario||old.replay_of!==replay_of)fail('Conflicting request');return old;}
    if(runs.length>=12)fail('Demo session run limit reached. Reload for a new session.');
    const template=scenarios[scenario]??fail('Unknown scenario');
    const trace_id=(++seq).toString(16).padStart(32,'0');
    const records=template.events.map(e=>({id:++seq,kind:e.kind,source:e.source,observed_at:now(),trace_id,payload:{...e,attributes:{'service.name':e.source,trace_id,'simulation.run_id':id,'simulation.scenario':scenario},...(e.kind==='trace'?{trace_id,span_id:seq.toString(16).padStart(16,'0')}:{})}}));
    events.unshift(...records.slice().reverse());
    const incident:Incident & {correlation_key:string}={correlation_key:'trace:'+trace_id,id:++seq,title:template.title,rule:'demo_fixture',severity:'high',status:'open',assignee:null,resolution:null,last_seen:now(),evidence_count:records.length,evidence_services:new Set(records.map(e=>e.source)).size};
    incidents.unshift(incident);timelines.set(incident.id,[]);analyses.set(incident.id,[]);
    records.forEach(e=>append(incident.id,'evidence',{},e));
    const run={id,scenario,trace_id,job_id:'demo-'+seq,event_count:records.length,replay_of,created_at:now(),reset_at:null,job_state:'completed',incident_id:incident.id};
    runs.unshift(run);return run;
  }
  generate('db_timeout','00000000-0000-4000-8000-000000000001',null);
  function page<T extends {id:number}>(rows:T[],params:URLSearchParams) {
    const limit=Math.min(100,Math.max(1,Number(params.get('limit')??25)));
    const filtered=rows.filter(row=>!params.has('before')||row.id<Number(params.get('before')));
    return {items:filtered.slice(0,limit),next_cursor:filtered.length>limit?filtered[limit-1].id:null};
  }
  return async <T>(path:string,init:RequestInit={}):Promise<T>=>{
    init.signal?.throwIfAborted();
    const [route,query]=path.split('?');const params=new URLSearchParams(query);
    const body=typeof init.body==='string'?JSON.parse(init.body):{};
    const post=init.method==='POST';
    let result:unknown;
    if(route==='/simulations'&&!post)result={items:runs};
    else if(route==='/simulate'&&post){
      if(body.action==='start')result=generate(body.scenario,body.request_id,null);
      else {
        const run=runs.find(r=>r.id===body.run_id)??fail('Run not found');
        if(body.action==='replay')result=generate(run.scenario as keyof typeof scenarios,body.request_id,run.id);
        else if(body.action==='reset'){run.reset_at??=now();result=run;}else fail('Invalid action');
      }
    }else if(route==='/summary'){
      const counts={open:0,in_progress:0,resolved:0,critical_active:0};
      for(const i of incidents){counts[i.status as 'open'|'in_progress'|'resolved']++;if(i.severity==='critical'&&i.status!=='resolved')counts.critical_active++;}
      result={incidents:counts,detection:{pending:0,dead:0},telemetry_last_24h:Object.fromEntries(['log','metric','trace'].map(k=>[k,events.filter(e=>e.kind===k).length]))};
    }else if(route==='/incidents')result=page(incidents.filter(i=>(!params.has('status')||i.status===params.get('status'))&&(!params.has('severity')||i.severity===params.get('severity'))),params);
    else if(route==='/telemetry')result=page(events.filter(e=>['kind','source','trace_id'].every(k=>!params.has(k)||e[k as 'kind'|'source'|'trace_id']===params.get(k))&&(!params.has('q')||JSON.stringify(e.payload).toLowerCase().includes(params.get('q')!.toLowerCase()))),params);
    else if(route==='/audit')result={items:[...reviews,...incidents.flatMap(i=>timelines.get(i.id)!.filter(a=>a.event_pk===null).map(a=>({...a,id:'workflow-'+a.id,incident_id:i.id})))].sort((a,b)=>b.recorded_at.localeCompare(a.recorded_at)).slice(0,50)};
    else {
      const match=route.match(/^\/incidents\/(\d+)(?:\/(.*))?$/)??fail('Unsupported demo route');
      const id=Number(match[1]),part=match[2],incident=incidents.find(i=>i.id===id)??fail('Incident not found');
      if(!part&&!post)result=incident;
      else if(part==='timeline'&&!post)result=page(timelines.get(id)!.filter(entry=>!params.has('event_id')||entry.event_pk===Number(params.get('event_id'))),params);
      else if(part==='workflow'&&post){
        const action=body.action;
        if(action==='assign'&&incident.status!=='resolved'&&body.assignee?.trim())incident.assignee=body.assignee.slice(0,100);
        else if(action==='set_severity'&&incident.status!=='resolved'&&['low','medium','high','critical'].includes(body.severity))incident.severity=body.severity;
        else if(action==='start'&&incident.status==='open'&&incident.assignee)incident.status='in_progress';
        else if(action==='resolve'&&incident.status==='in_progress'&&body.resolution?.trim()){incident.status='resolved';incident.resolution=body.resolution.slice(0,1000);}
        else if(action==='reopen'&&incident.status==='resolved'){incident.status='open';incident.resolution=null;}
        else fail('Invalid workflow transition');
        append(id,action,body);result=incident;
      }else if(part==='analyses'){
        const history=analyses.get(id)!;
        if(!post)result={...page(history,params),enabled:true,configured_provider:inference?'gemini-public-experimental':'mock'};
        else {
          if(history.length>=10)fail('Demo analysis limit reached');
          const run=runs.find(r=>r.incident_id===id)!;
          const evidence=events.filter(e=>e.trace_id===run.trace_id).map(e=>({event_id:e.id,service:e.source,kind:e.kind}));
          const ids=events.filter(e=>e.trace_id===run.trace_id).slice().reverse().slice(0,2).map(e=>e.id);
          const cause=run.scenario==='db_timeout'?'Possible database connectivity degradation':run.scenario==='memory_pressure'?'Possible worker memory pressure':'Possible upstream availability degradation';
          const row:Analysis={id:++seq,provider:'mock',requested_model:'deterministic-demo-fixture',model:'deterministic-demo-fixture',status:'completed',inference_kind:'mock',error_code:null,result:{decision:'analyzed',uncertainty:'High uncertainty. Fixed demonstration response, not genuine inference or a confirmed causal chain.',hypotheses:[{cause,reasoning:'The synthetic indicators warrant inspection; no causal diagnosis is established.',uncertainty:'high',evidence_ids:ids}],recommendations:[{action:'Inspect the cited service observations and confirm independently.',rationale:'Human verification is required before recovery.',evidence_ids:ids}]},evidence,latency_ms:null,input_tokens:null,output_tokens:null,provider_attempts:0,created_at:now(),review_status:'pending',review_notes:null,reviewer:null,reviewed_at:null};
          if(inference){
            const ordered=events.filter(e=>e.trace_id===run.trace_id).slice().reverse();
            if(inferenceBusy) row.fallback_reason='Another live request is running.';
            else {
              inferenceBusy=true;
              try {
                const outcome=await liveInference(inference,run.scenario,ordered,init.signal);
                Object.assign(row,outcome,{provider:'gemini',requested_model:'gemini-3.5-flash-lite'});
              } catch(error) {
                // Never display raw network errors, URLs or provider response text.
                row.fallback_reason=error instanceof Error && ['Daily demonstration quota reached.','The demonstration is rate limited. Try again later.','Another demonstration request is running.','Provider quota exhausted.','Provider response failed validation.','Live inference is disabled.'].includes(error.message) ? error.message : 'Live inference unavailable or invalid.';
              } finally {inferenceBusy=false;}
            }
          }
          if(history.length>=10)fail('Demo analysis limit reached');
          history.unshift(row);history.sort((a,b)=>b.id-a.id);result=row;
        }
      }else if(post&&/^analyses\/\d+\/review$/.test(part)){
        const row=analyses.get(id)!.find(r=>r.id===Number(part.split('/')[1]))??fail('Analysis not found');
        if(row.review_status!=='pending'||!['accepted','rejected'].includes(body.decision)||!body.notes?.trim())fail('Invalid review');
        row.review_status=body.decision;row.review_notes=body.notes.slice(0,1000);row.reviewer='demo-visitor';row.reviewed_at=now();
        reviews.unshift({id:'review-'+row.id,incident_id:id,action:'analysis_'+row.review_status,actor:'demo-visitor',recorded_at:row.reviewed_at,details:{analysis_id:row.id,notes:row.review_notes}});result=row;
      }else fail('Unsupported demo action');
    }
    return structuredClone(result) as T;
  };
}
