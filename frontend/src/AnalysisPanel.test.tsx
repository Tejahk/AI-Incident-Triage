// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import AnalysisPanel from './AnalysisPanel';

afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); });
const response = (data: unknown) => ({ ok: true, json: async () => data });
const record = {
  id: 1, provider: 'mock', requested_model: 'deterministic-mock', model: 'deterministic-mock',
  status: 'completed', inference_kind: 'mock', error_code: null, evidence: [{ event_id: 7, service: 'service-1', kind: 'log' }],
  result: { decision: 'analyzed', uncertainty: 'Mock only', hypotheses: [{ cause: 'Possible timeout', reasoning: 'Review evidence', uncertainty: 'high', evidence_ids: [7] }], recommendations: [{ action: 'Review logs', rationale: 'Confirm before changes', evidence_ids: [7] }] },
  latency_ms: 2, input_tokens: null, output_tokens: null, provider_attempts: 0,
  created_at: '2026-12-19T12:00:00Z', review_status: 'pending', review_notes: null, reviewer: null, reviewed_at: null,
};

it('shows visibly mocked analysis and submits explicit human review', async () => {
  let reviewed = false;
  const fetcher = vi.fn(async (url: string, init: RequestInit) => {
    expect(init.headers).toMatchObject({ Authorization: 'Bearer operator' });
    if (url.endsWith('/review')) {
      reviewed = true;
      expect(JSON.parse(init.body as string)).toEqual({ decision: 'accepted', notes: 'Checked original evidence' });
      return response({ ...record, review_status: 'accepted' });
    }
    return response({ enabled: true, configured_provider: 'mock', next_cursor: null, items: [{ ...record, review_status: reviewed ? 'accepted' : 'pending', review_notes: reviewed ? 'Checked original evidence' : null }] });
  });
  vi.stubGlobal('fetch', fetcher);
  render(<AnalysisPanel token="operator" incidentId={2} />);
  fireEvent.click(screen.getByRole('button',{ name: 'Open analysis' }));
  expect(await screen.findByText('MOCK RESPONSE · NO MODEL INFERENCE')).toBeVisible();
  expect(screen.getByText('Possible timeout')).toBeVisible();
  expect(screen.getAllByText('Event #7')).toHaveLength(2);
  expect(screen.getByText('Unavailable / Unavailable')).toBeVisible();
  fireEvent.change(screen.getByLabelText('Review notes'),{ target: { value: 'Checked original evidence' } });
  fireEvent.click(screen.getByRole('button',{ name: 'Accept analysis review' }));
  expect(await screen.findByText('accepted')).toBeVisible();
  expect(fetcher).toHaveBeenCalledWith('/api/ops/incidents/2/analyses/1/review',expect.objectContaining({ method: 'POST' }));
});

it('queues an analysis and reports abstention without displaying hypotheses', async () => {
  let queued = false;
  const abstained = { ...record, inference_kind: 'none', status: 'abstained', result: { decision: 'abstained', uncertainty: 'Insufficient evidence', hypotheses: [], recommendations: [] } };
  const fetcher = vi.fn(async (url: string, init: RequestInit) => {
    if (init.method === 'POST') { queued = true; return response({ ...record,status:'pending' }); }
    return response({ enabled: true, configured_provider: 'mock', next_cursor: null, items: queued ? [abstained] : [] });
  });
  vi.stubGlobal('fetch', fetcher);
  render(<AnalysisPanel token="operator" incidentId={2} />);
  fireEvent.click(screen.getByRole('button',{ name: 'Open analysis' }));
  await waitFor(() => expect(screen.getByRole('button',{ name: 'Request analysis' })).toBeEnabled());
  fireEvent.click(screen.getByRole('button',{ name: 'Request analysis' }));
  expect(await screen.findByText('Insufficient evidence')).toBeVisible();
  expect(screen.queryByText('Ranked root-cause hypotheses')).not.toBeInTheDocument();
  expect(fetcher).toHaveBeenCalledWith('/api/ops/incidents/2/analyses',expect.objectContaining({ method: 'POST' }));
});

const historyResponse = (items: unknown[] = [record]) => response({ enabled: true, configured_provider: 'mock', next_cursor: null, items });

it('reports initial loading and refresh progress, retaining the last successful timestamp on failure', async () => {
  vi.setSystemTime(new Date('2026-12-20T10:00:00Z'));
  let finishInitial!: (value: ReturnType<typeof response>) => void;
  let finishRefresh!: (value: ReturnType<typeof response>) => void;
  let failRefresh!: (error: Error) => void;
  const fetcher = vi.fn()
    .mockReturnValueOnce(new Promise(resolve => { finishInitial = resolve; }))
    .mockReturnValueOnce(new Promise(resolve => { finishRefresh = resolve; }))
    .mockReturnValueOnce(new Promise((_resolve, reject) => { failRefresh = reject; }))
    .mockResolvedValueOnce(historyResponse());
  vi.stubGlobal('fetch', fetcher);
  const { container } = render(<AnalysisPanel token="operator" incidentId={2} />);
  fireEvent.click(screen.getByRole('button', { name: 'Open analysis' }));
  expect(screen.getByRole('button', { name: 'Refreshing analysis…' })).toBeDisabled();
  expect(screen.getByRole('status')).toHaveTextContent('Loading analysis history… Not refreshed yet.');
  expect(container.querySelector('time')).toBeNull();
  await act(async () => finishInitial(historyResponse()));
  expect(screen.getByRole('button', { name: 'Refresh analysis' })).toBeEnabled();
  expect(container.querySelector('time')).toHaveAttribute('datetime', '2026-12-20T10:00:00.000Z');

  vi.setSystemTime(new Date('2026-12-20T10:01:00Z'));
  fireEvent.click(screen.getByRole('button', { name: 'Refresh analysis' }));
  const refreshingButton = screen.getByRole('button', { name: 'Refreshing analysis…' });
  expect(refreshingButton).toBeDisabled();
  expect(refreshingButton).toHaveAttribute('aria-busy', 'true');
  fireEvent.click(refreshingButton);
  expect(fetcher).toHaveBeenCalledTimes(2);
  expect(screen.getByText('Possible timeout')).toBeVisible();
  expect(container.querySelector('time')).toHaveAttribute('datetime', '2026-12-20T10:00:00.000Z');
  await act(async () => finishRefresh(historyResponse()));
  expect(container.querySelector('time')).toHaveAttribute('datetime', '2026-12-20T10:01:00.000Z');

  vi.setSystemTime(new Date('2026-12-20T10:02:00Z'));
  fireEvent.click(screen.getByRole('button', { name: 'Refresh analysis' }));
  await act(async () => failRefresh(new Error('Network unavailable')));
  expect(screen.getByRole('alert')).toHaveTextContent('Network unavailable');
  expect(screen.getByRole('status')).toHaveTextContent('Refresh failed. Last refreshed:');
  expect(container.querySelector('time')).toHaveAttribute('datetime', '2026-12-20T10:01:00.000Z');
  expect(screen.getByText('Possible timeout')).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'Refresh analysis' }));
  await waitFor(() => expect(container.querySelector('time')).toHaveAttribute('datetime', '2026-12-20T10:02:00.000Z'));
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
});

it('updates refresh feedback during automatic polling and stops polling when analysis completes', async () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date('2026-12-20T10:00:00Z'));
  const pending = { ...record, status: 'pending', result: null };
  let finishPoll!: (value: ReturnType<typeof response>) => void;
  const fetcher = vi.fn()
    .mockResolvedValueOnce(historyResponse([pending]))
    .mockReturnValueOnce(new Promise(resolve => { finishPoll = resolve; }));
  vi.stubGlobal('fetch', fetcher);
  const { container } = render(<AnalysisPanel token="operator" incidentId={2} />);
  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Open analysis' })));
  expect(screen.getByText('Analysis pending. Refreshing automatically.')).toBeVisible();
  await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
  expect(screen.getByRole('button', { name: 'Refreshing analysis…' })).toBeDisabled();
  expect(container.querySelector('time')).toHaveAttribute('datetime', '2026-12-20T10:00:00.000Z');
  await act(async () => finishPoll(historyResponse()));
  expect(container.querySelector('time')).toHaveAttribute('datetime', '2026-12-20T10:00:02.000Z');
  expect(screen.getByText('Possible timeout')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Refresh analysis' })).toBeEnabled();
  await act(async () => { await vi.advanceTimersByTimeAsync(4000); });
  expect(fetcher).toHaveBeenCalledTimes(2);
});
