import { expect, test } from 'vitest';
import snapshot from '../../demo/snapshot.json';

test('portfolio snapshot is a reconciled simulated-only mock workflow', () => {
  expect(snapshot.origin).toBe('simulated');
  expect(snapshot.summary.origin).toBe('simulated');
  expect(snapshot.receipt.accepted).toBe(snapshot.evidence.length);
  expect(snapshot.receipt.persisted).toBe(snapshot.receipt.accepted);
  expect(snapshot.receipt.duplicate_replay).toBe(snapshot.receipt.accepted);
  expect(snapshot.receipt.dead_jobs).toBe(0);
  expect(snapshot.analysis.inference_kind).toBe('mock');
  expect(snapshot.analysis.provider_attempts).toBe(0);
  expect(snapshot.analysis.review_notes).toContain('Automated smoke fixture');
  expect(snapshot.incident.status).toBe('resolved');
  const ids = new Set(snapshot.evidence.map(e => e.id));
  for (const item of [...snapshot.analysis.result.hypotheses, ...snapshot.analysis.result.recommendations]) {
    expect(item.evidence_ids.every(id => ids.has(id))).toBe(true);
  }
  expect(JSON.stringify(snapshot)).not.toMatch(/api[_-]?key|bearer\s|password\s*[:=]/i);
});
