export type Health = {
  api: 'Checking' | 'Available' | 'Unavailable';
  database: 'Checking' | 'Connected' | 'Unavailable' | 'Unknown';
};

export const initialHealth: Health = { api: 'Checking', database: 'Checking' };

export async function fetchHealth(signal: AbortSignal): Promise<Health> {
  try {
    const response = await fetch('/api/health', { signal, cache: 'no-store' });
    const body: unknown = await response.json();
    if (typeof body === 'object' && body !== null && 'status' in body && 'database' in body) {
      if (response.status === 200 && body.status === 'ok' && body.database === 'connected') {
        return { api: 'Available', database: 'Connected' };
      }
      if (response.status === 503 && body.status === 'unavailable' && body.database === 'unavailable') {
        return { api: 'Available', database: 'Unavailable' };
      }
    }
  } catch {
    // Transport failures and invalid responses must not appear healthy.
  }
  return { api: 'Unavailable', database: 'Unknown' };
}
