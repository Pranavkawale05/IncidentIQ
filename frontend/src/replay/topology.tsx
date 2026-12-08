import { useState } from 'react';
import { Background, Controls, MarkerType, Position, ReactFlow, type Node } from '@xyflow/react';
import { Badge, Page, Panel, Time, serviceLabel } from '../ui';
import { architecture } from './data';
import { Ranking, ScenarioSelect, useReplay } from './components';
import '@xyflow/react/dist/style.css';

const pairs = architecture.slice(0, -1).map((s, i) => [s, architecture[i + 1]]);

export default function Topology() {
  const { scenario } = useReplay();
  return <>
    <Page title="Service Topology" description="Explore the checkout dependency path and archived trace observations." action={<ScenarioSelect/>}/>
    <Graph key={scenario.id}/>
  </>;
}

function Graph() {
  const { scenario } = useReplay();
  const [selection, setSelection] = useState<string>('inventory');
  const archive = scenario.archive;
  const top = archive?.candidates[0];
  const nodes: Node[] = architecture.map((service, index) => {
    const origin = top?.service === service;
    const incident = archive?.incidents.find(i => i.service === service);
    return { id: service, position: { x: index * 210, y: index % 2 * 88 },
      width: 168, height: 68, draggable: false, selected: selection === service,
      sourcePosition: Position.Right, targetPosition: Position.Left,
      className: `public-flow-node ${origin ? 'origin' : ''}`,
      data: { label: <><strong>{serviceLabel(service)}</strong>
        <small>{origin ? 'Ranked cause' : incident ? 'Archived alert' : 'Checkout component'}</small></> } };
  });
  const edges = pairs.map(([source, target]) => {
    const observed = archive?.edges.find(edge => edge.source === source && edge.target === target);
    const impacted = observed && (observed.propagatedErrors > 0 || observed.slowChains > 0);
    const id = `${source}/${target}`;
    const stroke = impacted ? '#f3a0a2' : observed ? '#78ccc1' : '#8491a6';
    const label = !observed ? 'Architecture' : observed.propagatedErrors ? 'Propagated error' :
      observed.slowChains ? 'Slow chain' : 'Observed';
    return { id, source, target, selected: id === selection, label,
      style: { stroke, strokeWidth: id === selection ? 3 : 2, strokeDasharray: observed ? undefined : '6 5' },
      labelBgStyle: { fill: '#182333' }, labelStyle: { fill: '#d2dfeb' },
      markerEnd: { type: MarkerType.ArrowClosed, color: stroke },
    };
  });
  const edge = archive?.edges.find(e => `${e.source}/${e.target}` === selection);
  const node = nodes.find(n => n.id === selection);
  const [source, target] = selection.split('/');
  return <>
    <Panel title="Checkout dependencies" description={archive ? `${archive.id} · ${archive.traces} sampled traces · independent RCA capture` : 'Configured architecture · no incident snapshot retained'}>
      <div className="flow-space public-flow" aria-label="Checkout service dependency graph">
        <ReactFlow colorMode="dark" nodes={nodes} edges={edges} fitView fitViewOptions={{ padding: 0.16 }} minZoom={0.2}
          nodesConnectable={false} nodesDraggable={false} deleteKeyCode={null} proOptions={{ hideAttribution: true }}
          onNodeClick={(_, selected) => setSelection(selected.id)} onEdgeClick={(_, selected) => setSelection(selected.id)}
          onNodesChange={changes => {
            const selected = changes.find(change => change.type === 'select' && change.selected);
            if (selected?.type === 'select') setSelection(selected.id);
          }}
          onEdgesChange={changes => {
            const selected = changes.find(change => change.type === 'select' && change.selected);
            if (selected?.type === 'select') setSelection(selected.id);
          }}>
          <Background gap={19} color="#334454"/><Controls showInteractive={false}/>
        </ReactFlow>
      </div>
      <div className="panel-body stack">
        <div className="actions"><Badge tone="good">Observed trace relation</Badge><Badge>Configured architecture</Badge><Badge tone="danger">Recorded error or slow chain</Badge></div>
        <label className="field">Inspect node or edge<select value={selection} onChange={e => setSelection(e.target.value)}>
          {architecture.map(s => <option key={s} value={s}>{serviceLabel(s)}</option>)}
          {pairs.map(([a, b]) => <option key={`${a}/${b}`} value={`${a}/${b}`}>{serviceLabel(a)} → {serviceLabel(b)}</option>)}
        </select></label>
      </div>
    </Panel>
    <div className="content-grid">
      <Panel title={node ? serviceLabel(node.id) : `${serviceLabel(source)} → ${serviceLabel(target)}`}
        description={archive ? `${archive.id} · selected graph detail` : 'Configured topology'}>
        <div className="panel-body stack">
          {node ? <><p>{node.id === top?.service ? 'The archived Hybrid ranking selected this component as the leading candidate.' :
            archive?.incidents.some(i => i.service === node.id) ? 'A service incident was recorded in this snapshot.' :
            'No service incident for this component appears in the selected snapshot.'}</p>
            <p>Caller errors may be symptoms of a failed dependency. Local-origin evidence comes from the instrumented service spans.</p>
            {node.id === top?.service && top.paths.map(path => <Badge key={path.join('/')}>{path.map(serviceLabel).join(' → ')}</Badge>)}
          </> : edge ? <>
            <p>{edge.calls} sampled calls · {edge.propagatedErrors} carried correlated errors · {edge.slowChains} slow-chain observations.</p>
            <p className="muted">These counts describe the sampled archive window.</p>
          </> : <p>This configured relation had no linked call in the selected snapshot.</p>}
          {archive && <Time value={archive.timestamp}/>}
        </div>
      </Panel>
      <Ranking scenario={scenario} showTopologyLink={false}/>
    </div>
  </>;
}
