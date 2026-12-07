import { useState } from 'react';
import { createRoot } from 'react-dom/client';
import type { MetricKey } from './api';
import { Chart, metricLabels, palette } from './charts';
import { Badge, Panel, serviceLabel, Time } from './ui';
import recording from '../replay/recorded.json';
import benchmarks from './data/phase6-2026-12-07.json';
import './style.css';
import './replay.css';

const services = ['gateway', 'orders', 'inventory'] as const;
const checkpoints = [
  { label: 'Healthy workload', timestamp: recording.capture.fault, copy: 'Requests before the simulated fault.' },
  { label: 'Fault window', timestamp: recording.capture.reset, copy: 'Observed requests up to the reset.' },
  { label: 'Recovery', timestamp: recording.capture.end, copy: 'Full recording, including the recovery period.' },
];

function Replay() {
  const [selected, setSelected] = useState(2);
  const [metric, setMetric] = useState<MetricKey>('error_ratio');
  const checkpoint = checkpoints[selected];
  const [label, unit] = metricLabels[metric];
  const series = services.map((service, index) => ({
    label: serviceLabel(service), color: palette[index],
    points: recording.points.filter((point) => point.service === service &&
      Date.parse(point.timestamp) <= Date.parse(checkpoint.timestamp)).map((point) => ({
        timestamp: point.timestamp,
        value: point[metric] == null ? null : point[metric] * (metric === 'error_ratio' ? 100 : 1),
      })),
  }));
  const rca = benchmarks.rca.all_services.hybrid;
  const robust = benchmarks.external.methods.incidentiq_anomaly;
  return <main className="replay-page">
    <header className="page-heading">
      <div><h1>IncidentIQ</h1><p>Root cause intelligence for a local checkout service.</p></div>
      <Badge tone="warning">Recorded lab replay</Badge>
    </header>
    <Panel title={recording.scenario} description="Captured Prometheus telemetry from a controlled local lab run.">
      <div className="tabs padded" aria-label="Replay checkpoints">
        {checkpoints.map((stage, index) => <button key={stage.label} aria-pressed={selected === index}
          onClick={() => setSelected(index)}>{stage.label}</button>)}
      </div>
      <div className="panel-body replay-chart">
        <div className="replay-controls">
          <p>{checkpoint.copy} <Time value={checkpoint.timestamp}/></p>
          <label className="field">Metric
            <select value={metric} onChange={(event) => setMetric(event.target.value as MetricKey)}>
              {Object.entries(metricLabels).map(([key, value]) =>
                <option key={key} value={key}>{value[0]}</option>)}
            </select>
          </label>
        </div>
        <Chart series={series} unit={unit} label={label}/>
      </div>
    </Panel>
    <div className="content-grid replay-grid">
      <Panel title="Recorded investigation" description="A separate burst-workload trial of the same fault."
        action={<Badge>{recording.report.mode}</Badge>}>
        <div className="panel-body stack">
          <div className="info-row">Probable cause <strong>{recording.report.cause ? serviceLabel(recording.report.cause) : 'Insufficient evidence'}</strong></div>
          <div className="info-row">Trace samples <strong>{recording.report.trace_count}</strong></div>
          <div className="info-row">Evidence citations <strong>{recording.report.citation_count}</strong></div>
          <ul className="replay-facts">{recording.report.facts.map((fact) => <li key={fact}>{fact}</li>)}</ul>
        </div>
      </Panel>
      <Panel title="Measured results" description={benchmarks.version}>
        <div className="panel-body stack">
          <div className="info-row">Hybrid RCA Top-1 <strong>{Math.round(rca.top1 * rca.faults)}/{rca.faults} local faults</strong></div>
          <div className="info-row">External metric ranking Top-1 <strong>{Math.round(robust.top1 * benchmarks.external.cases)}/{benchmarks.external.cases} cases</strong></div>
          <p className="muted">Local Hybrid relies on trace evidence. The external RE1 subset contains metrics only, so Hybrid abstained.</p>
        </div>
      </Panel>
    </div>
  </main>;
}

createRoot(document.getElementById('root')!).render(<Replay/>);
