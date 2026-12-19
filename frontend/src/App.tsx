import { useEffect, useState } from 'react';
import { Activity, Database, RefreshCw, Server, ShieldCheck } from 'lucide-react';
import { fetchHealth, initialHealth } from './health';
import type { Health } from './health';

function Status({ value }: { value: string }) {
  const tone = value === 'Available' || value === 'Connected'
    ? 'positive' : value === 'Unavailable' ? 'negative' : 'neutral';
  return <span className={`status ${tone}`}><span className="status-dot" aria-hidden="true" />{value}</span>;
}

export default function App() {
  const [health, setHealth] = useState<Health>(initialHealth);
  const [checkedAt, setCheckedAt] = useState<Date | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort(), 8000);
    fetchHealth(controller.signal).then(result => {
      if (!active) return;
      setHealth(result);
      setCheckedAt(new Date());
      setBusy(false);
    }).finally(() => window.clearTimeout(timeout));
    return () => {
      active = false;
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, [attempt]);

  return (
    <div className="workspace">
      <a className="skip-link" href="#main">Skip to content</a>
      <aside className="sidebar">
        <div className="brand"><ShieldCheck size={23} aria-hidden="true" /><span>Incident Triage</span></div>
        <nav aria-label="Workspace">
          <a className="nav-active" href="#main" aria-current="page"><Activity size={18} aria-hidden="true" />System health</a>
        </nav>
        <div className="sidebar-footer">Foundation · Phase 2</div>
      </aside>
      <main id="main" tabIndex={-1}>
        <header className="topbar">Operations <span aria-hidden="true">/</span> System health</header>
        <section className="content" aria-labelledby="page-title">
          <div className="page-heading">
            <div>
              <h1 id="page-title">System health</h1>
              <p>Verify API availability and PostgreSQL connectivity.</p>
            </div>
            <button disabled={busy} onClick={() => { setBusy(true); setAttempt(n => n + 1); }}>
              <RefreshCw size={16} aria-hidden="true" />{busy ? 'Checking' : 'Check status'}
            </button>
          </div>
          <div className="panel" aria-busy={busy}>
            <div className="panel-heading"><h2>Service checks</h2><span>Live health endpoint</span></div>
            <div role="status" aria-live="polite">
              <div className="service"><Server size={21} aria-hidden="true" /><div><strong>FastAPI</strong><small>Health API response</small></div><Status value={health.api} /></div>
              <div className="service"><Database size={21} aria-hidden="true" /><div><strong>PostgreSQL</strong><small>Database connectivity</small></div><Status value={health.database} /></div>
            </div>
            <div className="panel-footer">{checkedAt ? <>Last checked: <time dateTime={checkedAt.toISOString()}>{checkedAt.toLocaleTimeString()}</time></> : 'Waiting for initial health response'}</div>
          </div>
          <p className="scope-note">Authenticated telemetry ingestion is available. Incident workflows and AI evaluation are not enabled.</p>
        </section>
      </main>
    </div>
  );
}
