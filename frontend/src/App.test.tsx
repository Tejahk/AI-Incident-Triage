// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from './App';

function response(status: number, body: unknown) {
  return { status, json: async () => body };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('system health', () => {
  it('shows confirmed health from the API', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response(200, { status: 'ok', database: 'connected' })));
    render(<App />);
    expect(await screen.findByText('Connected')).toBeVisible();
    expect(screen.getByText('Available')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Check status' })).toBeEnabled();
  });

  it('distinguishes API availability from database failure and retries', async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(response(503, { status: 'unavailable', database: 'unavailable' }))
      .mockResolvedValueOnce(response(200, { status: 'ok', database: 'connected' }));
    vi.stubGlobal('fetch', fetch);
    render(<App />);
    expect(await screen.findByText('Unavailable')).toBeVisible();
    expect(screen.getByText('Available')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'Check status' }));
    expect(await screen.findByText('Connected')).toBeVisible();
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it('does not infer database health from network failure', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));
    render(<App />);
    expect(await screen.findByText('Unknown')).toBeVisible();
    expect(screen.getByText('Unavailable')).toBeVisible();
  });

  it('rejects malformed health responses', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response(200, { status: 'ok' })));
    render(<App />);
    expect(await screen.findByText('Unknown')).toBeVisible();
  });
});
