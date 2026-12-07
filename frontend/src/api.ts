import { useEffect, useState } from 'react';
import { useOutletContext } from 'react-router-dom';

export type Service = 'gateway' | 'orders' | 'inventory';
export type MetricKey = 'requests_per_second' | 'p95_ms' | 'error_ratio';
export type Sample = { timestamp: string; value: number | null };
export type ServiceMetrics = Record<MetricKey, Sample[]> & { service: Service; scrape_up: boolean | null };
export type Metrics = { sampled_at: string; window_seconds: number; step_seconds: number; services: ServiceMetrics[] };
export type Point = { timestamp: string; service: Service; requests_per_second: number | null; p95_ms: number | null; error_ratio: number | null };
export type Score = { method: string; score: number | null; threshold: number | null; state: string };
export type Scored = { evidence: Point; scores: Score[] };
export type Current = { stale: boolean; sampled_at: string | null; services: Scored[] };
export type Model = { primary: string; step_seconds: number; model_status: string; model: { version: string; train_samples: number } | null; last_sample_at: string | null; last_collection_error: string | null };
export type Log = { timestamp: string; service: Service; level: string; event: string; path: string; status_code: number; duration_ms: number; trace_id: string; span_id: string };
export type Trace = { trace_id: string; services: string[]; span_count: number; started_at: string };
export type NormalTrace = { id: string; spans: { id: string; parent: string | null; service: string; kind: string; operation: string | null; duration_ms: number; error: boolean }[] };
export type Edge = { source: string; target: string; provenance: 'observed' | 'configured'; requests: number | null; errors: number | null; propagated_errors: number | null; p95_ms: number | null; last_observed: string | null; trace_ids: string[] };
export type Graph = { nodes: string[]; node_kinds: Record<string, string>; edges: Edge[]; cycles: boolean; source_available: boolean; sampled_traces: number; incomplete_traces: number; collected_at: string };
export type EdgeDetail = { edge: Edge; traces: NormalTrace[] };
export type Incident = { id: string; service: Service; status: 'active' | 'recovered'; severity: string; detected_at: string; recovered_at: string | null; model: string; score: number; evidence: Point };
export type Summary = { id: string; status: string; recovery_status: 'active' | 'recovered'; investigated_at: string; impacted_services: string[]; leading_candidate: string | null; incident_ids: string[] };
export type Candidate = { service: string; score: number; quality: string; supporting: string[]; contradictory: string[]; paths: string[][]; upstream: string[]; components: Record<string, number> };
export type Ranking = { method: string; status: string; candidates: Candidate[] };
export type Citation = { id: string; kind: string; detail?: string; description?: string; timestamp?: string; trace_id: string | null; span_id: string | null };
export type Investigation = Omit<Summary, 'incident_ids' | 'leading_candidate'> & { incidents: Incident[]; rankings: Ranking[]; evidence: Citation[]; source_gaps: string[]; recovered_at: string | null; created_at: string };
export type Mode = 'keyword' | 'semantic' | 'hybrid';
export type SearchInput = { query: string; mode: Mode; service?: string; tag?: string; k: number };
export type Hit = { chunk_id: string; excerpt: string; score: number; document: { id: string; title: string; version: string; source: string; body: string; action: string; recovery: string; tags: string[]; services: string[] } };
export type SearchResult = { mode: Mode; requested: Mode; index_version: string; embedding: string | null; fallback: string | null; hits: Hit[] };
export type Fact = { id: string; text: string; references: string[] };
export type Report = {
  generated_at: string; investigation_id: string; execution_mode: string; model: string | null; provider_note: string | null;
  summary: Fact[]; timeline: Fact[]; probable_cause: string | null; evidence_quality: string; propagation: string[][];
  propagation_evidence?: Fact[]; supporting: string[]; contradictory: string[]; hypotheses: Ranking[]; affected_services: string[];
  usage: { input_tokens: number | null; output_tokens: number | null } | null;
  history: { id: string; probable_cause: string | null; recovered_at: string }[];
  retrieval: SearchResult; recommendations: { document_id: string; action: string; recovery_check: string }[];
  citations: Citation[]; missing: string[]; limitations: string[];
};
export type Run = { id: string; incident_id: string; version: number; state: string; steps: string[]; elapsed_ms: number | null; error: string | null; workflow: string; created_at: string; report: Report | null };
export type RunPreview = Omit<Run, 'report'> & { report: Pick<Report, 'execution_mode' | 'probable_cause' | 'summary'> | null };
export type Provider = { mode: string; configured: boolean; model: string | null; reason: string | null };
export type System = {
  environment: string; demo_enabled: boolean | null; knowledge: { ready: boolean; embedding: string | null; version: string; fallback: string | null; topics: string[]; documents: number } | null;
  retention: { observations_hours: number | null; archive_limit: number; reports_limit: number };
  lab: Record<string, { demo_enabled: boolean; active: boolean; remaining_seconds: number } | null>;
};

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
export async function request<T>(path: string, signal?: AbortSignal, body?: unknown): Promise<T> {
  const response = await fetch(path, {
    signal, ...(body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  });
  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null);
    const detail = payload && typeof payload === 'object' && 'detail' in payload && typeof payload.detail === 'string' ? payload.detail : null;
    throw new ApiError(response.status, detail ?? `Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

export type Resource<T> = { path: string | null; data?: T; error?: string; loading: boolean; refreshed?: number };
export function useResource<T>(path: string | null, interval = 0) {
  const [version, setVersion] = useState(0);
  const [state, setState] = useState<Resource<T>>({ path, loading: !!path });
  useEffect(() => {
    if (!path) return;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    const controller = new AbortController();
    const read = async () => {
      const timeout = new AbortController();
      const deadline = setTimeout(() => timeout.abort(), 8000);
      try {
        const data = await request<T>(path, AbortSignal.any([controller.signal, timeout.signal]));
        if (!disposed) setState({ path, data, refreshed: Date.now(), loading: false });
      } catch (error) {
        if (!disposed) setState((previous) => ({
          ...(previous.path === path ? previous : {}), path, loading: false,
          error: timeout.signal.aborted ? 'The backend did not respond in time.' : error instanceof Error ? error.message : 'Request failed',
        }));
      } finally {
        clearTimeout(deadline);
        if (!disposed && interval) timer = setTimeout(read, interval);
      }
    };
    void read();
    return () => { disposed = true; controller.abort(); clearTimeout(timer); };
  }, [path, interval, version]);
  return { ...(state.path === path ? state : { path, loading: !!path }), retry: () => setVersion((n) => n + 1) };
}

export function params(path: string, values: Record<string, string | number>) {
  return `${path}?${new URLSearchParams(Object.entries(values).map(([key, value]) => [key, String(value)]))}`;
}

export function useWorkspace() {
  return useOutletContext<{
    metrics: ReturnType<typeof useResource<Metrics>>;
    system: ReturnType<typeof useResource<System>>;
  }>();
}
