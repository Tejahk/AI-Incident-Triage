export async function request<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch('/api/ops' + path, { ...init, cache: 'no-store', headers: { Authorization: 'Bearer ' + token, ...(init.body ? { 'Content-Type': 'application/json' } : {}) } });
  if (!response.ok) throw new Error(response.status === 401 ? 'Invalid operator credential. Sign out and try again.' : response.status === 409 ? 'Incident state changed. Refresh and retry.' : 'Request failed (' + response.status + ').');
  return response.json() as Promise<T>;
}

/** Limit one browser session to the API operations pool budget.
 * Queued work retains its original signal, including its wait deadline.
 */
export function boundedClient(token: string) {
  let active = 0;
  const waiting: (() => void)[] = [];
  const pump = () => {
    while (active < 2 && waiting.length) waiting.shift()!();
  };
  return <T>(path: string, init: RequestInit = {}): Promise<T> => new Promise((resolve, reject) => {
    if (waiting.length >= 24) { reject(new Error('Too many pending operations. Refresh and retry.')); return; }
    waiting.push(() => {
      if (init.signal?.aborted) { reject(init.signal.reason); return; }
      active++;
      request<T>(token, path, init).then(resolve, reject).finally(() => { active--; pump(); });
    });
    pump();
  });
}
