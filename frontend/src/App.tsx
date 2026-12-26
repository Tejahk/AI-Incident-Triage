import { useEffect, useMemo, useState } from 'react';
import { Database, RefreshCw, Server } from 'lucide-react';
import { fetchHealth, initialHealth } from './api/health';
import type { Health } from './api/health';
import ProductWorkspace from './workspace/ProductWorkspace';
import { boundedClient, request } from './api/operationsApi';
import type { Origin, OpsClient } from './workspace/types';
import type { FormEvent } from 'react';

function Status({ value }: { value: string }) {
  const tone = value === 'Available' || value === 'Connected'
    ? 'positive' : value === 'Unavailable' ? 'negative' : 'neutral';
  return <span className={`status ${tone}`}><span className="status-dot" aria-hidden="true" />{value}</span>;
}

export default function App() {
  const [credential, setCredential] = useState('');
  const [session, setSession] = useState<{token:string;origin:Origin}|null>(null);
  const [error, setError] = useState('');
  const [signingIn, setSigningIn] = useState(false);
  const client=useMemo<OpsClient|null>(()=>session?boundedClient(session.token):null,[session]);
  async function signIn(e:FormEvent) {
    e.preventDefault();setSigningIn(true);setError('');
    try {
      const {origin}=await request<{origin:Origin}>(credential,'/session',{signal:AbortSignal.timeout(8000)});
      if(origin!=='real'&&origin!=='simulated')throw new Error('Invalid session response');
      setSession({token:credential,origin});setCredential('');
    } catch(e){setError(e instanceof Error?e.message:'Sign-in failed');} finally {setSigningIn(false);}
  }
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

  const healthPanel=<section className="health-checks">          <div className="page-heading">
            <div>
              <h2>System health</h2>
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
          <p className="scope-note">Rule-based detection and evidence-grounded analysis are available when configured.</p>
</section>;
  const access=<form className="panel login" onSubmit={signIn}><h2>Operator access</h2><label>Operator token<input type="password" autoComplete="off" required value={credential} onChange={e=>setCredential(e.target.value)}/></label><button disabled={signingIn}>{signingIn?'Signing in…':'Sign in'}</button>{error&&<p role="alert">{error}</p>}</form>;
  return <ProductWorkspace key={session?.origin??"signed-out"} client={client} origin={session?.origin??null} access={access} health={healthPanel} signOut={()=>setSession(null)}/>;
}
