// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { createDemoClient } from '../../demo/demoClient';
import { boundedClient } from '../api/operationsApi';
import { Detail, type Page, type Timeline } from '../workspace/Records';
import type { Analysis, History } from '../workspace/InvestigationPanel';
import type { OpsClient } from '../workspace/types';

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
const incidentId = 9;
const base = '/incidents/' + incidentId;
const targetPath = (id: number) => base + '/timeline?limit=1&event_id=' + id;
const destination = (id: number) => screen.findByRole('region', { name: 'Cited evidence event #' + id });
const buttons = (id: number) => screen.getAllByRole('button', { name: new RegExp('^Event #' + id + ' ·') });
async function seed() {
  const demo = createDemoClient();
  const row = await demo<Analysis>(base + '/analyses', { method: 'POST' });
  const ids = row.result!.hypotheses[0].evidence_ids;
  const all = await demo<Page<Timeline>>(base + '/timeline?limit=100');
  return { demo, row, ids, all };
}
async function open(client: OpsClient) {
  render(<Detail client={client} id={incidentId} request={1} revision={0} refresh={() => {}} close={() => {}} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Open analysis' }));
  await screen.findByText('Ranked root-cause hypotheses');
}
async function assertRecord(id: number, expected: Timeline) {
  const region = await destination(id);
  const summary = await within(region).findByText('Telemetry evidence');
  expect(summary.closest('details')).toHaveAttribute('open');
  expect(within(region).getByText(JSON.stringify(expected.payload, null, 2), { normalizer: s => s })).toBeVisible();
  expect(region).toHaveFocus();
  expect(region).toHaveClass('cited-evidence');
  return { region, summary };
}

it('opens exact demo citations from hypotheses and recommendations, outside the timeline page, and reopens on repeat', async () => {
  const { demo, ids, all } = await seed();
  const fetcher = vi.fn(); vi.stubGlobal('fetch', fetcher);
  // One row per ordinary timeline page, but exact lookup still uses event_pk.
  const calls: string[] = [];
  const client: OpsClient = <T,>(path: string, init?: RequestInit) => {
    calls.push(path);
    return demo<T>(path.replace('/timeline?limit=25', '/timeline?limit=1'), init);
  };
  const other = await demo<{incident_id:number}>('/simulate', { method:'POST', body: JSON.stringify({action:'start',scenario:'memory_pressure',request_id:'other'}) });
  expect(await demo<Page<Timeline>>('/incidents/'+other.incident_id+'/timeline?event_id='+ids[0])).toEqual({items:[],next_cursor:null});
  await open(client);
  await screen.findByRole('button', { name: 'Next page' });
  await waitFor(() => expect(screen.getByRole('button', { name: 'Next page' })).toBeEnabled());
  expect(all.items[0].event_pk).not.toBe(ids[0]);
  fireEvent.click(buttons(ids[0])[0]);
  const expected = all.items.find(item => item.event_pk === ids[0])!;
  const { region, summary } = await assertRecord(ids[0], expected);
  expect(calls).toContain(targetPath(ids[0]));
  // Simulate the native disclosure being collapsed before clicking again.
  summary.closest('details')!.open = false;
  fireEvent.click(buttons(ids[0])[1]);
  const reopened = await assertRecord(ids[0], expected);
  expect(reopened.region).not.toBe(region);
  fireEvent.click(within(reopened.region).getByRole('button', { name: 'Dismiss evidence' }));
  expect(buttons(ids[0])[1]).toHaveFocus();
  expect(screen.queryByRole('region', { name: 'Cited evidence event #' + ids[0] })).toBeNull();
  expect(calls.filter(path => path.includes('/timeline?limit=25'))).toEqual([base + '/timeline?limit=25']);
  expect(screen.getByRole('button', { name: 'Next page' })).toBeEnabled();
  expect(fetcher).not.toHaveBeenCalled();
});

it('uses the authenticated exact lookup, ignores canceled results, and handles missing evidence and retry', async () => {
  const { demo, row, ids, all } = await seed();
  let release!: (value: Page<Timeline>) => void;
  const old = new Promise<Page<Timeline>>(resolve => { release = resolve; });
  let oldSignal: AbortSignal | null | undefined;
  let attempts = 0;
  const missing = 99991;
  // Snapshot membership alone is not proof the original record still exists.
  row.evidence.push({event_id:missing,service:'service-9',kind:'log'});
  row.result!.hypotheses[0].evidence_ids.push(missing, 99992);
  const history: History = {items:[row],enabled:true,configured_provider:'mock',next_cursor:null};
  const fetcher = vi.fn(async (url: string, init: RequestInit) => {
    expect(init.headers).toMatchObject({Authorization:'Bearer fixture-operator'});
    expect(init.cache).toBe('no-store');
    const path = url.replace('/api/ops','');
    let data: unknown;
    if (path.startsWith(base+'/analyses?')) data = history;
    else if (path === targetPath(ids[0])) {
      oldSignal = init.signal; data = await old; // intentionally ignore abort
    } else if (path === targetPath(ids[1]) && ++attempts === 1) {
      return {ok:false,status:503};
    } else data = await demo(path, init);
    return {ok:true,json:async()=>data};
  });
  vi.stubGlobal('fetch', fetcher);
  await open(boundedClient('fixture-operator'));
  expect(screen.getAllByText('· Not in analysis snapshot', {exact:false})).toHaveLength(2);
  expect(screen.queryByRole('button', {name:/Event #99992/})).toBeNull();
  fireEvent.click(buttons(ids[0])[0]);
  expect(await within(await destination(ids[0])).findByText('Loading cited evidence…')).toBeVisible();
  await waitFor(() => expect(oldSignal).toBeDefined());
  fireEvent.click(buttons(ids[1])[1]);
  const failed = await destination(ids[1]);
  expect(await within(failed).findByRole('alert')).toHaveTextContent('Unable to load cited evidence');
  expect(oldSignal?.aborted).toBe(true);
  fireEvent.click(within(failed).getByRole('button', {name:'Retry evidence'}));
  await assertRecord(ids[1], all.items.find(item=>item.event_pk===ids[1])!);
  await act(async () => release({items:[all.items.find(item=>item.event_pk===ids[0])!],next_cursor:null}));
  expect(screen.queryByRole('region',{name:'Cited evidence event #'+ids[0]})).toBeNull();
  expect(await destination(ids[1])).toHaveFocus();
  fireEvent.click(buttons(missing)[0]);
  const unavailable = await destination(missing);
  expect(await within(unavailable).findByRole('alert')).toHaveTextContent('Event #'+missing+' is unavailable');
  expect(within(unavailable).queryByText('Telemetry evidence')).toBeNull();
  expect(unavailable).toHaveFocus();
  expect(fetcher.mock.calls.some(([path]) => path.includes('event_id=99992'))).toBe(false);
});
