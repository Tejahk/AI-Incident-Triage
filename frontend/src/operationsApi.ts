export async function request<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch('/api/ops' + path, { ...init, cache: 'no-store', headers: { Authorization: 'Bearer ' + token, ...(init.body ? { 'Content-Type': 'application/json' } : {}) } });
  if (!response.ok) throw new Error(response.status === 401 ? 'Invalid operator credential. Sign out and try again.' : response.status === 409 ? 'Incident state changed. Refresh and retry.' : 'Request failed (' + response.status + ').');
  return response.json() as Promise<T>;
}
