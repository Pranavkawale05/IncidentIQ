import publicData from '../../replay/public-v2.json';
import benchmark from '../data/phase6-2026-12-07.json';

export const scenarios = {
  inventory_latency: ['Inventory latency', 'A bounded delay in the stock lookup exercises latency-based detection.'],
  database_query_error: ['PostgreSQL query errors', 'A failed query can surface as an inventory, orders and gateway error.'],
  inventory_error: ['Inventory local errors', 'Stock handler failures propagate through the checkout request chain.'],
  orders_error: ['Orders local errors', 'Order handler failures can surface as checkout errors at ingress.'],
  gateway_error: ['Gateway local errors', 'The failure originates at checkout ingress.'],
  healthy: ['Healthy workload control', 'A variable workload without a configured fault.'],
} as const;

export type ScenarioId = keyof typeof scenarios;
export type Metric = 'requests_per_second' | 'p95_ms' | 'error_ratio';
export type Point = Record<Metric, number | null> & { service: string; timestamp: string };
export type Capture = {
  id: string; workload: string; start: string; fault: string | null; reset: string | null;
  end: string; evaluationGap: string[] | null; points: Point[];
};
export type Incident = {
  id: string; service: string; severity: string; score: number; detected: string;
  status: string; recovered: string | null;
};
export type Archive = {
  id: string; timestamp: string; status: string; traces: number;
  edges: { source: string; target: string; calls: number; propagatedErrors: number; slowChains: number }[];
  candidates: { service: string; score: number; quality: string; paths: string[][] }[];
  incidents: Incident[];
  scores: { service: string; timestamp: string; score: number | null; anomalous: boolean }[];
};
export type Evidence = {
  alias: string; kind: string; service?: string; timestamp?: string; duration?: number;
  error?: boolean; localOrigin?: boolean; errorRatio?: number | null; p95?: number | null;
};
export type Report = {
  source: string; timestamp: string; mode: string; cause: string | null; quality: string;
  steps: string[]; citationCount: number; traceCount: number; retrievalMode: string;
  tools: { tool: string; status: string; items: number }[];
  facts: { text: string; references: string[] }[]; evidence: Evidence[];
  recommendations: { runbook: string; action: string; recovery: string }[];
};
export type Scenario = {
  id: string; detector: Capture; archive: Archive | null; report: Report | null;
  rcaControl: string | null;
};
export type Runbook = {
  id: string; title: string; services: string[]; tags: string[];
  body: string; action: string; recovery: string;
};
export const data: { version: string; benchmark: string; scenarios: Scenario[]; runbooks: Runbook[] } = publicData;
export const project = 'https://github.com/Pranavkawale05/IncidentIQ';
export const docs = (file: string) => project + '/blob/master/docs/' + file + '.md';
export const architecture = ['gateway', 'orders', 'inventory', 'postgres'] as const;
export const benchmarkContext = {
  containers: 10, checkoutResponses: 3717, backendTests: 55, memoryMiB: 711.22,
  history: { fullBytes: 448475, compactBytes: 13433 },
  api: [
    ['Health', 0.57, 0.96, 38], ['Service status', 1.49, 2.50, 47],
    ['Prometheus metrics', 18.12, 19.62, 13216], ['Current detector state', 1.66, 2.05, 1865],
    ['Latest service incidents', 1.75, 2.08, 5065], ['Graph', 0.83, 1.04, 1690],
    ['12 full investigator reports', 19.69, 20.86, 448475],
    ['12 compact investigator previews', 17.55, 21.58, 13433],
  ] as [string, number, number, number][],
};
export { benchmark };
