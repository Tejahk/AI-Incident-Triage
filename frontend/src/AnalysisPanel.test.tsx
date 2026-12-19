// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import AnalysisPanel from './AnalysisPanel';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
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
