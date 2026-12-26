import { useMemo } from 'react';
import { request } from '../api/operationsApi';
import type { OpsClient } from '../workspace/types';
import InvestigationPanel from '../workspace/InvestigationPanel';
export default function AnalysisPanel({ token, incidentId }: { token: string; incidentId: number }) {
  const client = useMemo<OpsClient>(() => (path, init) => request(token, path, init), [token]);
  return <InvestigationPanel client={client} incidentId={incidentId} />;
}
