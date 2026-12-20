import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { Activity, BrainCircuit, Database, ListChecks, ShieldCheck } from 'lucide-react';
import snapshot from './snapshot.json';
import '../src/styles.css';
import './style.css';

const s = snapshot;
const timestamp = (value: string) => new Date(value).toLocaleString('en-GB', { timeZone: 'UTC', dateStyle: 'medium', timeStyle: 'medium' }) + ' UTC';
const label = (value: string) => value.replaceAll('_', ' ');
function Citations({ ids }: { ids: number[] }) {
  return <ul className="citation-list" aria-label="Supporting evidence">{ids.map(id => <li key={id}><a href={'#event-' + id}>Event #{id}</a></li>)}</ul>;
}

function App() {
  return <div className="workspace demo">
    <a className="skip-link" href="#main">Skip to content</a>
    <aside className="sidebar">
      <div className="brand"><ShieldCheck size={23} aria-hidden="true" /><span>Incident Triage</span></div>
      <nav aria-label="Recorded workflow">
        <a href="#overview"><Activity size={18} aria-hidden="true" /> Workflow</a>
        <a href="#evidence"><Database size={18} aria-hidden="true" /> Evidence</a>
        <a href="#analysis"><BrainCircuit size={18} aria-hidden="true" /> Analysis</a>
        <a href="#timeline"><ListChecks size={18} aria-hidden="true" /> Timeline</a>
      </nav>
      <div className="sidebar-footer">Portfolio demo · Read only</div>
    </aside>
    <main id="main">
      <header className="topbar">Operations <span aria-hidden="true">/</span> Recorded workflow</header>
      <div className="content operations">
        <div className="page-heading" id="overview">
          <div><h1>Incident operations</h1><p>Captured from an isolated PostgreSQL workflow check.</p></div>
          <a className="repo-link" href="https://github.com/Tejahk/AI-Incident-Triage">Source repository</a>
        </div>
        <div className="origin-banner simulated"><strong>SIMULATED DATA · READ ONLY</strong> Recorded {timestamp(s.captured_at)}. No live API or model calls.</div>
        <div className="metrics">
          {([['Accepted events',s.receipt.accepted],['Persisted events',s.receipt.persisted],['Duplicate replay',s.receipt.duplicate_replay],['Resolved incidents',s.summary.incidents.resolved]] as const).map(([name,value]) =>
            <div className="metric" key={name}><span>{name}</span><strong>{value}</strong></div>)}
        </div>
        <section className="panel records" aria-labelledby="incident-title">
          <div className="panel-heading"><h2 id="incident-title">Incident #{s.incident.id} · {s.incident.title}</h2><span className="demo-resolved">{label(s.incident.status)}</span></div>
          <div className="detail-body">
            <div className="detail-meta"><span className={'severity ' + s.incident.severity}>{s.incident.severity}</span><span>Assignee: {s.incident.assignee}</span><span>{s.evidence.length} evidence records · {s.incident.evidence_services} services</span></div>
            <p>{s.incident.resolution}</p>
          </div>
        </section>
        <section id="evidence" className="panel records" aria-labelledby="evidence-title">
          <div className="panel-heading"><h2 id="evidence-title">Linked telemetry</h2><span>Actual stored synthetic observations</span></div>
          <div className="detail-body demo-evidence">
            {s.evidence.map(event => <article className="demo-event" id={'event-' + event.id} key={event.id}>
              <div><strong>Event #{event.id}</strong><span className="demo-type">{event.kind}</span></div>
              <p>{event.observation}</p><small>{event.source} · {timestamp(event.observed_at)}</small>
            </article>)}
          </div>
        </section>
        <section id="analysis" className="panel records" aria-labelledby="analysis-title">
          <div className="panel-heading"><h2 id="analysis-title">Incident analysis #{s.analysis.id}</h2><span>Human review workflow</span></div>
          <div className="detail-body analysis-result">
            <div className="origin-banner simulated"><strong>MOCK RESPONSE · NO MODEL INFERENCE</strong> {s.analysis.model} · {s.analysis.provider_attempts} provider attempts</div>
            <p>{s.analysis.result.uncertainty}</p>
            <h4>Ranked diagnostic lead</h4>
            <ol className="hypotheses">{s.analysis.result.hypotheses.map(h => <li key={h.cause}><strong>{h.cause}</strong><p>Uncertainty: {h.uncertainty}. {h.reasoning}</p><Citations ids={h.evidence_ids} /></li>)}</ol>
            <h4>Recommended diagnostic checks</h4>
            <ul className="hypotheses">{s.analysis.result.recommendations.map(r => <li key={r.action}><strong>{r.action}</strong><p>{r.rationale}</p><Citations ids={r.evidence_ids}/></li>)}</ul>
            <div className="review-panel"><h4>Recorded review: {s.analysis.review_status}</h4><p>{s.analysis.review_notes}</p></div>
          </div>
        </section>
        <section id="timeline" className="panel records" aria-labelledby="timeline-title">
          <div className="panel-heading"><h2 id="timeline-title">Evidence and activity timeline</h2><span>Recording order, not causal order</span></div>
          <div className="detail-body"><ol className="timeline">{s.timeline.map((record,i) => <li key={i}><strong>{label(record.action)}</strong>{record.event_id && <> · <a href={'#event-' + record.event_id}>Event #{record.event_id}</a></>}<small>{timestamp(record.recorded_at)}</small></li>)}</ol></div>
        </section>
        <p className="scope-note">Single recorded smoke workflow, not a benchmark or accuracy guarantee. Private deployment supports authenticated operations; this static demo cannot modify records.</p>
      </div>
    </main>
  </div>;
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
