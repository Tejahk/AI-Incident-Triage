export type OpsClient = <T>(path: string, init?: RequestInit) => Promise<T>;
export type Origin = 'real' | 'simulated';
export type View = 'incidents' | 'telemetry';
export type Section = 'command' | 'telemetry' | 'topology' | 'evaluation' | 'audit';
export type Run = {
  id: string; scenario: string; trace_id: string; job_id: string; event_count: number;
  replay_of: string | null; created_at: string; reset_at: string | null;
  job_state: string; incident_id: number | null;
};
export type AuditEntry = { incident_id: number; action: string; actor: string; recorded_at: string; details: unknown };

// The browser deadline includes free-host wake-up plus the bounded API request.
export const PUBLIC_DEMO_PROVIDER = 'gemini-public-experimental';
export const PUBLIC_DEMO_TIMEOUT_MS = 110_000;
export const PUBLIC_DEMO_READY_MS = 80_000;
