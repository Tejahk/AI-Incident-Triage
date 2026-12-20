// CI wrapper preserves the existing CLI benchmark and exports the canonical
// k6 handleSummary data format (not the legacy --summary-export format).
export { options, setup, default, teardown } from './ingestion.js';
export function handleSummary(data) {
  return { '/reports/summary.json': JSON.stringify(data, null, 2) };
}
