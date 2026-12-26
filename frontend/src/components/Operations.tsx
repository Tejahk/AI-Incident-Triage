import { useMemo, useState } from 'react';
import type { FormEvent } from 'react';
import { request } from '../api/operationsApi';
import { Dashboard } from '../workspace/Records';
import type { Origin, View, OpsClient } from '../workspace/types';

export default function Operations({ view }: { view: View }) {
  const [credential, setCredential] = useState('');
  const [session, setSession] = useState<{ token: string; origin: Origin } | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const client = useMemo<OpsClient>(() => (path, init) => request(session?.token ?? '', path, init), [session]);
  async function signIn(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError('');
    try {
      const { origin } = await request<{ origin: Origin }>(credential, '/session', { signal: AbortSignal.timeout(8000) });
      if (origin !== 'real' && origin !== 'simulated') throw new Error('Invalid session response');
      setSession({ token: credential, origin }); setCredential('');
    } catch (e) { setError(e instanceof Error ? e.message : 'Sign-in failed'); }
    finally { setBusy(false); }
  }
  return <section className="content operations">{session ? <Dashboard key={view} client={client} origin={session.origin} view={view} signOut={() => setSession(null)} /> : <><h1>Operator access</h1><p>Use the operator credential for the real or simulated environment.</p><form className="panel login" onSubmit={signIn}><label>Operator token<input type="password" autoComplete="off" required value={credential} onChange={e => setCredential(e.target.value)} /></label><button disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>{error && <p role="alert">{error}</p>}</form></>}</section>;
}
