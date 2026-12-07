import { Background, BackgroundVariant, Controls, MarkerType, Position, ReactFlow, type Node, type Edge as FlowEdge } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { ArrowRight, GitBranch } from 'lucide-react';
import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { type Current, type Edge, type EdgeDetail, type Graph, type Investigation, type Model, type Summary, useResource } from '../api';
import { Badge, Empty, format, Page, Panel, ResourceView, ServiceName, serviceLabel, short, TextLink, Time } from '../ui';

const nodeSize = { width: 146, height: 72 };
const nodeHandles: Node['handles'] = [
  { type: 'target', position: Position.Left, x: -2, y: nodeSize.height / 2 - 3, width: 6, height: 6 },
  { type: 'source', position: Position.Right, x: nodeSize.width - 4, y: nodeSize.height / 2 - 3, width: 6, height: 6 },
];

function layout(graph: Graph) {
  const levels = Object.fromEntries(graph.nodes.map((node) => [node, 0]));
  const pending = new Set(graph.nodes);
  while (pending.size) {
    const node = [...pending].find((candidate) => !graph.edges.some((edge) => edge.target === candidate && pending.has(edge.source)));
    if (!node) break;
    pending.delete(node);
    for (const edge of graph.edges.filter((edge) => edge.source === node)) levels[edge.target] = Math.max(levels[edge.target], levels[node] + 1);
  }
  const rows: Record<number, number> = {};
  return Object.fromEntries(graph.nodes.map((node) => {
    const level = levels[node];
    const row = rows[level] ?? 0;
    rows[level] = row + 1;
    return [node, { x: level * 205, y: row * 115 }];
  }));
}

function MapView({ graph, active, paths, onNode, onEdge, selection }: {
  graph: Graph; active: string | null; paths: string[][]; onNode: (name: string) => void; onEdge: (edge: Edge) => void; selection: string | null;
}) {
  const positions = useMemo(() => layout(graph), [graph]);
  const current = useResource<Current>('/api/anomalies/current', 8000);
  const model = useResource<Model>('/api/models', 15000);
  const nodes = useMemo<Node[]>(() => graph.nodes.map((node) => {
    const status = !current.data?.stale && !current.error ? current.data?.services.find((row) => row.evidence.service === node)?.scores.find((score) => score.method === (model.error ? undefined : model.data?.primary))?.state : null;
    const database = graph.node_kinds[node] === 'database';
    // Fixed cards and handles let React Flow render and fit before ResizeObserver delivers measurements.
    return { id: node, position: positions[node], ...nodeSize, measured: nodeSize, handles: nodeHandles,
      sourcePosition: Position.Right, targetPosition: Position.Left, draggable: false, selected: node === selection,
      data: { label: <><ServiceName name={node}/><small>{node === active ? 'Leading candidate' : database ? 'Database' : status === 'normal' ? 'Reporting' : status?.replaceAll('_',' ') ?? 'Telemetry unavailable'}</small></> },
      className: `flow-service ${node === active ? 'root-node' : status === 'anomalous' ? 'affected-node' : ''}`,
    };
  }), [graph, positions, current.data, current.error, model.data, model.error, active, selection]);
  const edges: FlowEdge[] = graph.edges.map((edge) => {
    const causal = paths.some((path) => path.some((node, i) => node === edge.source && path[i + 1] === edge.target));
    const color = causal ? '#f1bc77' : edge.provenance === 'configured' ? '#526581' : '#45b49f';
    return { id: `${edge.source}:${edge.target}`, source: edge.source, target: edge.target,
      type: 'smoothstep', style: { stroke: color, strokeWidth: causal ? 2.6 : 1.8, strokeDasharray: edge.provenance === 'configured' ? '5 5' : undefined },
      markerEnd: { type: MarkerType.ArrowClosed, color }, ariaLabel: `${edge.source} to ${edge.target}, ${edge.provenance}` };
  });
  return <div className="flow-space" aria-label="Interactive service topology">
    <ReactFlow minZoom={.2} maxZoom={2.4} nodes={nodes} edges={edges} colorMode="dark" proOptions={{ hideAttribution: true }}
      onInit={(flow) => { void flow.fitView(); }} nodesConnectable={false} onNodeClick={(_, node) => onNode(node.id)}
      onEdgeClick={(_, edge) => { const found = graph.edges.find((item) => item.source === edge.source && item.target === edge.target); if (found) onEdge(found); }}>
      <Background variant={BackgroundVariant.Dots} gap={22} size={1}/><Controls showInteractive={false}/>
    </ReactFlow>
  </div>;
}

export function Topology() {
  const [query, setQuery] = useSearchParams();
  const [edge, setEdge] = useState<Edge | null>(null);
  const node = query.get('node');
  const graph = useResource<Graph>('/api/rca/graph', 8500);
  const active = useResource<Summary[]>('/api/rca/incidents?status=active&limit=10', 8500);
  const group = query.get('incident') ?? active.data?.find((row) => row.leading_candidate)?.id;
  const investigation = useResource<Investigation>(group ? `/api/rca/incidents/${encodeURIComponent(group)}` : null, 10000);
  const top = investigation.data?.rankings?.find((ranking) => ranking.method === 'hybrid' && ranking.status === 'ranked')?.candidates[0];
  const detail = useResource<EdgeDetail>(edge ? `/api/rca/graph/edges/${encodeURIComponent(edge.source)}/${encodeURIComponent(edge.target)}` : null, 8000);
  const edgeInfo = detail.data?.edge ?? edge;
  const selectNode = (name: string) => { setEdge(null); setQuery((prev) => { const next = new URLSearchParams(prev); next.set('node', name); return next; }); };
  return <Page title="Service topology" description="Caller-to-dependency relationships from Jaeger traces." action={<TextLink to="/monitoring">Live monitoring</TextLink>}>
    <ResourceView resource={graph}>{(data) => <>
      <div className="context-bar"><Badge tone={data.source_available ? 'good' : 'warning'}>{data.source_available ? 'Jaeger reporting' : 'Trace source incomplete'}</Badge>
        <span>{data.sampled_traces} sampled traces</span><span>{data.incomplete_traces} incomplete</span><span>Collected <Time value={data.collected_at}/></span>
        {data.cycles && <Badge tone="warning">Cycle observed</Badge>}</div>
      <div className="detail-grid"><Panel title="Dependency map" description="Arrows follow the direction of the request." action={<GitBranch size={18}/>}>
        {data.nodes.length ? <MapView graph={data} active={top?.service ?? null} paths={top?.paths ?? []} onNode={selectNode} onEdge={setEdge} selection={node}/>
          : <Empty>No graph nodes available.</Empty>}
        <div className="graph-legend"><span><i/> Observed</span><span><i className="dashed"/> Configured fallback</span><span><i className="path"/> Evidence path</span></div>
      </Panel>
      <Panel title={edgeInfo ? 'Dependency details' : 'Component details'} className="detail-panel">
        {edgeInfo ? <div className="panel-body stack">
          <h3>{serviceLabel(edgeInfo.source)} → {serviceLabel(edgeInfo.target)}</h3><Badge>{edgeInfo.provenance}</Badge>
          {edgeInfo.provenance === 'configured' ? <p>Configured relationship. No observed calls are available.</p> : <>
            <dl className="properties"><div><dt>Calls</dt><dd>{format(edgeInfo.requests)}</dd></div><div><dt>Errors</dt><dd>{format(edgeInfo.errors)}</dd></div><div><dt>Propagated errors</dt><dd>{format(edgeInfo.propagated_errors)}</dd></div><div><dt>P95 span</dt><dd>{format(edgeInfo.p95_ms)} ms</dd></div><div><dt>Observed</dt><dd><Time value={edgeInfo.last_observed}/></dd></div></dl>
            <h4>Supporting traces</h4><div className="stack">{edgeInfo.trace_ids.map((id) => <a className="mono" key={id} href={`http://127.0.0.1:16686/trace/${id}`}>{id}</a>)}</div>
            {detail.data?.traces.slice(0, 2).map((trace) => <details key={trace.id}><summary>{short(trace.id)} · {trace.spans.length} archived spans</summary><ul>{trace.spans.map((span) => <li key={span.id}>{span.service} · {span.operation ?? span.kind} · {format(span.duration_ms)} ms {span.error ? '· error' : ''}</li>)}</ul></details>)}
          </>}
        </div> : node && data.nodes.includes(node) ? <div className="panel-body stack"><ServiceName name={node}/><Badge>{data.node_kinds[node] === 'database' ? 'Database' : 'HTTP service'}</Badge>
          {top?.service === node && <Badge tone="warning">Leading cause · heuristic {format(top.score)}</Badge>}
          {data.node_kinds[node] === 'service' && <TextLink to={`/monitoring?service=${node}`}>Inspect service telemetry</TextLink>}
          <h4>Adjacent dependencies</h4>{data.edges.filter((item) => item.source === node || item.target === node).map((item) => <button className="button" key={`${item.source}-${item.target}`} onClick={() => setEdge(item)}>{serviceLabel(item.source)} <ArrowRight size={13}/> {serviceLabel(item.target)}</button>)}
        </div> : <Empty>Select a component or relationship.</Empty>}
      </Panel></div>
      {top && <Panel title="Failure propagation" description="Observed paths supporting the current investigation">
        <div className="panel-body stack">{top.paths.length ? top.paths.map((path) => <code key={path.join('-')}>{path.map(serviceLabel).join(' → ')}</code>) : <p>No propagation path resolved.</p>}
          <Link className="text-link" to={`/incidents/${group}`}>Open correlated incident</Link></div>
      </Panel>}
    </>}</ResourceView>
  </Page>;
}
