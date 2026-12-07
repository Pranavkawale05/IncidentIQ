import { useState } from 'react';
import { usePolling } from './detection';
import { AiInvestigator } from './investigator';

type Edge = {
  source: string; target: string; provenance: 'observed' | 'configured'; requests: number | null;
  errors: number | null; propagated_errors: number | null; p95_ms: number | null; trace_ids: string[];
};
type Graph = {
  nodes: string[]; node_kinds: Record<string, "service" | "database">; edges: Edge[]; cycles: boolean; source_available: boolean;
  sampled_traces: number; incomplete_traces: number;
};
type Summary = {
  id: string; status: string; recovery_status: string; impacted_services: string[];
  leading_candidate: string | null;
};
type Candidate = {
  service: string; score: number; quality: string; supporting: string[]; contradictory: string[];
  paths: string[][]; components: Record<string, number>;
};
type Evidence = {
  id: string; kind: string; service: string; timestamp: string; description: string; trace_id: string | null;
};
type Investigation = {
  rankings: { method: string; status: string; candidates: Candidate[] }[];
  evidence: Evidence[];
  metrics: object[];
  logs: object[];
  traces: object[];
  source_gaps: string[];
};
type Current = {
  stale: boolean;
  services: { evidence: { service: string }; scores: { method: string; state: string }[] }[];
};

function EdgeDetails({ edge }: { edge: Edge }) {
  return <div className="edge-evidence">
    <strong>{edge.source} → {edge.target}</strong>
    {edge.provenance === 'configured' ? <p>Configured fallback. Waiting for a linked trace.</p> : <>
      <p>{edge.requests} sampled calls · {edge.errors} errors · {edge.propagated_errors} propagated · {edge.p95_ms?.toFixed(1)} ms p95</p>
      <div className="trace-links">{edge.trace_ids.map((id) =>
        <a key={id} href={`http://127.0.0.1:16686/trace/${id}`}>{id}</a>)}</div>
    </>}
  </div>;
}

function ServiceGraph({ graph, leading }: { graph: Graph; leading?: string | null }) {
  const [selected, select] = useState<Edge | undefined>();
  const current = usePolling<Current>('/api/anomalies/current');
  const positions = new Map(graph.nodes.map((node, index) => [node, 100 + index * 200]));
  const activeEdge = graph.edges.find((edge) => edge.source === selected?.source && edge.target === selected?.target);
  return <>
    <div className="graph-viewport">
      <svg viewBox={`0 0 ${graph.nodes.length * 200} 132`} role="img" aria-label="Caller-to-dependency graph">
        <defs><marker id="dependency-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7"
          markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#7da4ad"/></marker></defs>
        {graph.edges.map((edge) => {
          const start = positions.get(edge.source);
          const end = positions.get(edge.target);
          if (start === undefined || end === undefined) return null;
          const direction = Math.sign(end - start);
          const curve = (Math.abs(end - start) > 200 || direction < 0) ? 9 : 66;
          return <path key={`${edge.source}-${edge.target}`} d={`M ${start + 63 * direction} 66 Q ${(start + end) / 2} ${curve} ${end - 67 * direction} 66`}
            fill="none" stroke={edge.errors ? '#f39b76' : '#7da4ad'} strokeWidth={2}
            strokeDasharray={edge.provenance === 'configured' ? '5 5' : undefined} markerEnd="url(#dependency-arrow)" />;
        })}
        {graph.nodes.map((node) => {
          const row = current.data?.services.find((service) => service.evidence.service === node);
          const state = !current.error && !current.data?.stale
            ? row?.scores.find((score) => score.method === 'threshold')?.state : undefined;
          const databaseEdges = graph.edges.filter((edge) => edge.target === node && edge.provenance === 'observed');
          const label = state ?? (graph.node_kinds?.[node] === 'database' && databaseEdges.length
            ? databaseEdges.some((edge) => edge.errors) ? 'errors observed' : 'calls observed'
            : 'status unavailable');
          const x = positions.get(node) ?? 0;
          return <g key={node}>
            <rect x={x - 63} y="41" width="126" height="50" rx="8" fill="#1a2a32"
              stroke={node === leading ? '#ffc099' : label === 'anomalous' ? '#f39b76' : '#426471'} strokeWidth={node === leading ? 3 : 1}/>
            <text x={x} y="62" textAnchor="middle" fill="#e8f1f0" fontSize="15">{node}</text>
            <text x={x} y="80" textAnchor="middle" fill="#a9bdc3" fontSize="11">{label.replaceAll('_', ' ')}</text>
          </g>;
        })}
      </svg>
    </div>
    <p className="footnote">{graph.sampled_traces} sampled traces · {graph.incomplete_traces} incomplete
      {graph.cycles && ' · cycle observed'}{!graph.source_available && ' · Jaeger partially unavailable'}</p>
    <div className="rca-actions" aria-label="Inspect a dependency edge">
      {graph.edges.map((edge) => <button type="button" key={`${edge.source}-${edge.target}`}
        onClick={() => select(edge)} aria-pressed={edge === activeEdge}>
        {edge.source} → {edge.target}{edge.provenance === 'configured' && ' (configured)'}
      </button>)}
    </div>
    {activeEdge && <EdgeDetails edge={activeEdge} />}
  </>;
}

function EvidenceList({ title, ids, evidence }: { title: string; ids: string[]; evidence: Evidence[] }) {
  return <div className="rca-evidence">
    <h4>{title}</h4>
    {ids.length === 0 ? <p>None captured.</p> : <ul>{ids.map((id) => {
      const item = evidence.find((entry) => entry.id === id);
      return item && <li key={id}><strong>{item.service}</strong> · {item.description}
        <small className="muted">{item.kind} · {new Date(item.timestamp).toISOString()}</small>
        {item.trace_id && <a href={`http://127.0.0.1:16686/trace/${item.trace_id}`}>Open Jaeger trace</a>}
      </li>;
    })}</ul>}
  </div>;
}

function InvestigationPanel({ selected }: { selected: Summary }) {
  const response = usePolling<Investigation>(`/api/rca/incidents/${selected.id}`, 7000);
  const [choice, choose] = useState<string>();
  const data = response.data;
  const hybrid = data?.rankings.find((rank) => rank.method === 'hybrid');
  const candidate = hybrid?.candidates.find((entry) => entry.service === choice) ?? hybrid?.candidates[0];
  if (response.error && !data) return <p className="notice">{response.error}</p>;
  if (!data) return <p>Loading investigation…</p>;
  return <>
    {response.error && <p className="notice">{response.error} · last snapshot</p>}
    <p>{selected.recovery_status} · {selected.impacted_services.join(', ')} · {selected.id}</p>
    {hybrid?.status === 'insufficient_evidence' && <p className="notice">Insufficient evidence to attribute a root cause.</p>}
    {!!data.source_gaps.length && <p className="notice">Source gaps: {data.source_gaps.join(', ')}</p>}
    <div className="rca-actions" aria-label="Inspect root cause candidates">
      {hybrid?.candidates.map((entry) => <button key={entry.service} type="button"
        aria-pressed={entry.service === candidate?.service} onClick={() => choose(entry.service)}>
        {entry.service} · {entry.score.toFixed(2)}
      </button>)}
    </div>
    {candidate && <>
      <p className="footnote">{candidate.quality} evidence · Scores are heuristic</p>
      {!!candidate.paths.length && <div className="rca-paths">
        {candidate.paths.map((path) => <p key={path.join('>')}>{path.join(' → ')}</p>)}
        <small className="muted">Caller to implicated dependency. The observed impact travels back toward callers.</small>
      </div>}
      <div className="rca-columns">
        <EvidenceList title="Supporting evidence" ids={candidate.supporting} evidence={data.evidence} />
        <EvidenceList title="Contradictory evidence" ids={candidate.contradictory} evidence={data.evidence} />
      </div>
    </>}
    <details><summary>Saved observations, logs and trace spans</summary>
      <pre>{JSON.stringify({ metrics: data.metrics, logs: data.logs, traces: data.traces }, null, 2)}</pre>
    </details>
  </>;
}

export function RCAPanel() {
  const graph = usePolling<Graph>('/api/rca/graph');
  const incidents = usePolling<Summary[]>('/api/rca/incidents');
  const [selectedId, setSelection] = useState<string>();
  const selected = incidents.data?.find((item) => item.id === selectedId) ?? incidents.data?.[0];
  return <section className="detection-section" aria-labelledby="rca-title">
    <h2 id="rca-title">Dependency graph and root cause</h2>
    {graph.error && <p className="notice">{graph.error}</p>}
    {graph.data ? <ServiceGraph graph={graph.data} leading={selected?.recovery_status === 'active' ? selected.leading_candidate : null}/>
      : !graph.error && <p>Loading traced dependencies…</p>}
    <h3 className="rca-subheading">Correlated incidents</h3>
    {incidents.error && <p className="notice">{incidents.error}</p>}
    {incidents.data?.length === 0 && <p>No correlated incidents.</p>}
    {selected && <>
      <label className="service-select">Investigation
        <select value={selected.id} onChange={(event) => setSelection(event.target.value)}>
          {incidents.data?.map((row) => <option key={row.id} value={row.id}>
            {row.recovery_status} · {row.leading_candidate ?? 'insufficient evidence'} · {row.id.slice(0, 8)}
          </option>)}
        </select>
      </label>
      <InvestigationPanel key={selected.id} selected={selected} />
      <AiInvestigator key={selected.id} incidentId={selected.id} />
    </>}
  </section>;
}
