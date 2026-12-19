// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import Operations from './Operations';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const json = (body: unknown) => ({ ok: true, json: async () => body });
const incident = { id: 7, title: 'Trace anomaly', rule: 'trace_correlation', severity: 'high', status: 'open', assignee: null, resolution: null, last_seen: '2026-12-19T12:00:00Z', evidence_count: 1, evidence_services: 1 };
const counts = { incidents: { open: 1, in_progress: 0, resolved: 0, critical_active: 0 }, telemetry_last_24h: { log: 2 }, detection: { pending: 0, dead: 0 } };

it('authenticates an origin, shows records, and sends an audited workflow request', async () => {
  const fetcher = vi.fn(async (url: string, init: RequestInit) => {
    expect(init.headers).toMatchObject({ Authorization: 'Bearer operator-secret' });
    if (url.endsWith('/session')) return json({ origin: 'simulated' });
    if (url.endsWith('/summary')) return json(counts);
    if (url.endsWith('/workflow')) return json({ ...incident, assignee: 'Alice' });
    if (url.includes('/timeline')) return json({ items: [{ id: 2, action: 'evidence', actor: 'detector', recorded_at: incident.last_seen, event_pk: 8, source: 'api', kind: 'log', observed_at: incident.last_seen, payload: { message: 'Failed request' } }], next_cursor: null });
    if (url.endsWith('/7')) return json(incident);
    return json({ items: [incident], next_cursor: null });
  });
  vi.stubGlobal('fetch', fetcher);
  render(<Operations view="incidents" />);
  fireEvent.change(screen.getByLabelText('Operator token'), { target: { value: 'operator-secret' } });
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
  expect(await screen.findByText('SIMULATED DATA')).toBeVisible();
  fireEvent.click(await screen.findByRole('button', { name: '#7 Trace anomaly' }));
  expect(await screen.findByText('Telemetry evidence')).toBeVisible();
  fireEvent.change(screen.getByLabelText('Assignee'), { target: { value: 'Alice' } });
  fireEvent.click(screen.getByRole('button', { name: 'Assign' }));
  expect(fetcher).toHaveBeenCalledWith('/api/ops/incidents/7/workflow', expect.objectContaining({ method: 'POST', body: '{"action":"assign","assignee":"Alice"}' }));
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }));
  expect(screen.getByLabelText('Operator token')).toHaveValue('');
  expect(screen.queryByText('SIMULATED DATA')).not.toBeInTheDocument();
});

it('filters and pages authenticated telemetry with an explicit real origin label', async () => {
  const fetcher = vi.fn(async (url: string) => {
    if (url.endsWith('/session')) return json({ origin: 'real' });
    if (url.endsWith('/summary')) return json(counts);
    return json({ items: [{ id: 10, source: 'laptop', kind: 'metric', observed_at: incident.last_seen, payload: { value: 42 } }], next_cursor: 10 });
  });
  vi.stubGlobal('fetch', fetcher);
  render(<Operations view="telemetry" />);
  fireEvent.change(screen.getByLabelText('Operator token'), { target: { value: 'operator-secret' } });
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
  expect(await screen.findByText('REAL DATA')).toBeVisible();
  expect(await screen.findByText('laptop')).toBeVisible();
  fireEvent.change(screen.getByLabelText('Source'), { target: { value: 'laptop' } });
  fireEvent.click(screen.getByRole('button', { name: 'Search' }));
  expect(fetcher).toHaveBeenCalledWith('/api/ops/telemetry?limit=25&source=laptop', expect.anything());
  await screen.findByText('laptop');
  fireEvent.click(screen.getByRole('button', { name: 'Next page' }));
  expect(fetcher).toHaveBeenCalledWith('/api/ops/telemetry?limit=25&source=laptop&before=10', expect.anything());
});
