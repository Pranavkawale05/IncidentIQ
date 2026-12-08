import { useEffect, useState } from 'react';
import { Activity, ArrowRight, Boxes, BrainCircuit, Play, Timer } from 'lucide-react';
import { Chart, metricLabels, palette } from '../charts';
import { Badge, Empty, Page, Panel, Time, format, serviceLabel } from '../ui';
import { architecture, benchmark, benchmarkContext, data, docs, scenarios, type Capture, type Metric } from './data';
import { Destination, Ranking, ScenarioSelect, Timeline, scenarioName, stageAt, stageChoices, useReplay, type Stage } from './components';

const httpServices = architecture.slice(0, 3);

function MetricChart({ capture, metric, service, stage, cursor, mask = false }: {
  capture: Capture; metric: Metric; service: string; stage: Stage; cursor?: number; mask?: boolean;
}) {
  const [label, unit] = metricLabels[metric];
  const times = [...new Set(capture.points.map(p => p.timestamp))].filter(timestamp => {
    const time = Date.parse(timestamp);
    return (cursor === undefined || time <= cursor) && (stage === 'All' || stageAt(capture, time) === stage);
  });
  const points = new Map(capture.points.map(point => [`${point.service}/${point.timestamp}`, point]));
  const series = httpServices.filter(s => service === 'all' || service === s).map(s => ({
    label: serviceLabel(s), color: palette[httpServices.indexOf(s)],
    points: times.map(timestamp => {
      const inGap = mask && s === 'inventory' && capture.evaluationGap
        && timestamp >= capture.evaluationGap[0] && timestamp < capture.evaluationGap[1];
      const value = inGap ? null : points.get(`${s}/${timestamp}`)?.[metric];
      return { timestamp, value: value == null ? null : value * (metric === 'error_ratio' ? 100 : 1) };
    }),
  }));
  return <Chart series={series} label={label} unit={unit}/>;
}

function MetricSelect({ value, onChange }: { value: Metric; onChange: (value: Metric) => void }) {
  return <label className="field">Metric<select value={value} onChange={e => onChange(e.target.value as Metric)}>
    {Object.entries(metricLabels).map(([id, [label]]) => <option key={id} value={id}>{label}</option>)}
  </select></label>;
}

function Stages({ capture, stage, setStage }: { capture: Capture; stage: Stage; setStage: (stage: Stage) => void }) {
  return <div className="tabs record-tabs" aria-label="Recorded stages">{stageChoices(capture).map(value =>
    <button key={value} aria-pressed={stage === value} onClick={() => setStage(value)}>{value}</button>)}</div>;
}

function TelemetryPanel({ overview = false }: { overview?: boolean }) {
  const { scenario } = useReplay();
  const capture = scenario.detector;
  const [metric, setMetric] = useState<Metric>('error_ratio');
  const [stage, setStage] = useState<Stage>('All');
  const [service, setService] = useState('all');
  const [mask, setMask] = useState(false);
  const retained = capture.points.filter(p => (service === 'all' || p.service === service) &&
    (stage === 'All' || stageAt(capture, Date.parse(p.timestamp)) === stage));
  const values = retained.flatMap(p => {
    const gap = capture.evaluationGap;
    const missing = mask && gap && p.service === 'inventory' && p.timestamp >= gap[0] && p.timestamp < gap[1];
    return missing || p[metric] == null ? [] : [p[metric]! * (metric === 'error_ratio' ? 100 : 1)];
  });
  const [, unit] = metricLabels[metric];
  return <Panel title="Recorded telemetry" description={`${capture.id} · ${capture.workload} workload · Prometheus observations (UTC)`}>
    <div className="panel-body stack">
      <Stages capture={capture} stage={stage} setStage={setStage}/>
      <div className="actions">
        <MetricSelect value={metric} onChange={setMetric}/>
        {!overview && <label className="field">Service<select value={service} onChange={e => setService(e.target.value)}>
          <option value="all">All HTTP services</option>
          {httpServices.map(s => <option key={s} value={s}>{serviceLabel(s)}</option>)}
          <option value="postgres">PostgreSQL</option>
        </select></label>}
        {!overview && capture.evaluationGap && <label className="record-check"><input type="checkbox" checked={mask}
          onChange={e => setMask(e.target.checked)}/> Show benchmark telemetry mask</label>}
      </div>
      {service === 'postgres' ? <Empty>PostgreSQL has no independent HTTP metrics in this recording.</Empty>
        : <MetricChart capture={capture} metric={metric} service={service} stage={stage} mask={mask}/>}
      {mask && <p className="muted">The held-out detector evaluation masked Inventory during a prespecified gap. The original scrape values are retained in the recording.</p>}
      {!overview && service !== 'postgres' && <p className="muted">{values.length} available samples · {retained.length - values.length} missing
        {values.length > 0 && ` · Range ${format(Math.min(...values))}–${format(Math.max(...values))} ${unit}`}</p>}
    </div>
  </Panel>;
}

export function Overview() {
  const { scenario, startTour } = useReplay();
  const { detector, report } = scenario;
  const splits = Object.values(benchmark.detection.splits);
  const hybrid = benchmark.rca.all_services.hybrid;
  const citations = benchmark.investigation.modes.deterministic;
  const cards = [
    ['Detector observations', format(splits.reduce((sum, value) => sum + value.observations, 0), 0), `${splits.reduce((sum, value) => sum + value.runs, 0)} independent runs`, Activity],
    ['Checkout responses', format(benchmarkContext.checkoutResponses, 0), 'Phase 6 detector collection', Timer],
    ['Hybrid RCA Top-1', `${Math.round(hybrid.top1 * hybrid.faults)}/${hybrid.faults}`, 'Held-out local faults', Boxes],
    ['Valid evidence references', `${citations.valid_references}/${citations.references}`, 'Per evaluated reporting configuration', BrainCircuit],
  ] as const;
  return <>
    <section className="public-hero">
      <div><h1>IncidentIQ</h1><p>Agentic AIOps &amp; Real-Time Root Cause Intelligence Platform</p>
        <p>Follow a checkout failure from recorded telemetry to ranked causes and verified investigation evidence.</p></div>
      <button className="button primary" onClick={startTour}><Play size={15}/>Explore guided demo</button>
    </section>
    <div className="public-toolbar"><Badge tone={detector.fault ? 'warning' : 'good'}>{detector.fault ? 'Recorded fault and recovery' : 'Recorded healthy control'}</Badge>
      <ScenarioSelect/></div>
    <div className="stats-grid">{cards.map(([label, value, note, Icon]) => <div className="stat" key={label}>
      <div className="stat-head">{label}<Icon size={16} aria-hidden="true"/></div><div className="stat-value">{value}</div>
      <p className="stat-detail">{note}</p></div>)}</div>
    <div className="overview-grid">
      <TelemetryPanel key={scenario.id} overview/>
      <Ranking scenario={scenario}/>
    </div>
    <div className="content-grid">
      <Panel title="Recorded investigation" description="Deterministic evidence projection">
        <div className="panel-body stack"><Badge tone="info">Recorded lab replay</Badge>
          {report ? <><h3>{serviceLabel(report.cause!)} ranked first</h3>
            <p>{report.source} · {report.traceCount} trace samples · {report.citationCount} validated citations in the full report.</p></>
            : <Empty>No public report is available for this scenario.</Empty>}
          <Destination to="/investigator">Review investigation</Destination></div>
      </Panel>
      <Panel title="Recorded incident timeline" description={`${detector.id} · experiment boundaries`}>
        <div className="panel-body stack"><Timeline capture={detector}/><Destination to="/lab">Replay observations</Destination></div>
      </Panel>
    </div>
    <Panel title="How IncidentIQ works" description={`${benchmarkContext.containers} Compose containers · ${benchmarkContext.backendTests} passing Phase 6 backend tests`}>
      <div className="panel-body stack">
        <div className="public-chain">{['Telemetry', 'Anomaly detection', 'Incident correlation', 'Graph-based RCA', 'Evidence collection', 'Runbook retrieval', 'Verified investigation', 'Recorded recovery'].map((item, i) =>
          <span key={item}>{i > 0 && <ArrowRight size={13} aria-hidden="true"/>}{item}</span>)}</div>
        <div className="actions"><Destination to="/settings">System architecture</Destination><Destination to="/evaluation">Measured results</Destination>
          <a className="button" href={docs('ARCHITECTURE')}>Architecture documentation ↗</a></div>
      </div>
    </Panel>
  </>;
}

export function Monitoring() {
  const { scenario } = useReplay();
  const archive = scenario.archive;
  const states = httpServices.map(service => {
    const latest = archive?.scores.filter(m => m.service === service).at(-1);
    const state = latest?.score == null ? 'Unavailable' : latest.anomalous ? 'Threshold anomaly' : 'No threshold anomaly';
    return { service, state };
  });
  return <>
    <Page title="Monitoring" description="Inspect aligned service windows around a recorded experiment." action={<ScenarioSelect/>}/>
    <TelemetryPanel key={scenario.id}/>
    <div className="content-grid">
      <Panel title="Capture timeline" description="Stage filters use the recorded fault acknowledgement and reset.">
        <div className="panel-body"><Timeline capture={scenario.detector}/></div>
      </Panel>
      <Panel title="Recorded anomaly scores" description={archive ? `${archive.id} · separate RCA trial · archived threshold scores` : 'Independent RCA control'}>
        <div className="panel-body stack">{archive?.scores.length ? <><Chart label="Threshold anomaly score" unit="score"
          series={httpServices.map((service, i) => ({ label: serviceLabel(service), color: palette[i],
            points: [...new Set(archive.scores.map(m => m.timestamp))].sort().map(timestamp => ({
              timestamp, value: archive.scores.find(m => m.service === service && m.timestamp === timestamp)?.score ?? null,
            })),
          }))}/><div className="actions" aria-label="Last archived threshold state">
            {states.map(({ service, state }) => <Badge key={service} tone={state === 'Threshold anomaly' ? 'danger' : state === 'Unavailable' ? 'neutral' : 'good'}>
              {serviceLabel(service)} · {state}</Badge>)}
          </div></> : <Empty>No anomaly-score snapshot is available.</Empty>}</div>
      </Panel>
    </div>
  </>;
}

function Playback({ capture }: { capture: Capture }) {
  const start = Date.parse(capture.start);
  const duration = Date.parse(capture.end) - start;
  const [elapsed, setElapsed] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(5);
  const [metric, setMetric] = useState<Metric>('error_ratio');
  const playActive = playing && elapsed < duration;
  useEffect(() => {
    if (!playActive) return;
    let lastTick = performance.now();
    const timer = window.setInterval(() => {
      const now = performance.now();
      const advance = (now - lastTick) * speed;
      lastTick = now;
      setElapsed(previous => Math.min(duration, previous + advance));
    }, 100);
    return () => window.clearInterval(timer);
  }, [playActive, speed, duration]);
  function seek(next: number) {
    setPlaying(false);
    setElapsed(next);
  }
  return <Panel title="Recording player" description={`${capture.id} · ${capture.workload} workload · ${format(duration / 1000)} seconds recorded`}>
    <div className="panel-body stack">
      <div className="actions">
        <button className="button primary" onClick={() => {
          if (elapsed >= duration) setElapsed(0);
          setPlaying(!playActive);
        }}>{playActive ? 'Pause' : elapsed > 0 && elapsed < duration ? 'Resume' : 'Play recording'}</button>
        <button className="button" onClick={() => seek(0)}>Reset playback</button>
        {capture.fault && <button className="button" onClick={() => seek(Date.parse(capture.fault!) - start)}>Replay fault</button>}
        {capture.reset && <button className="button" onClick={() => seek(Date.parse(capture.reset!) - start)}>View recovery</button>}
      </div>
      <div className="public-scrub">
        <label className="field">Recording position
          <input type="range" min={0} max={duration} step="any" value={elapsed}
            aria-valuetext={`${format(elapsed / 1000, 1)} seconds · ${stageAt(capture, start + elapsed)}`}
            onKeyDown={event => {
              if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
              event.preventDefault();
              seek(Math.max(0, Math.min(duration, elapsed + (event.key === 'ArrowLeft' ? -5000 : 5000))));
            }}
            onChange={event => seek(Number(event.target.value))}/>
        </label>
        <span className="mono">{format(elapsed / 1000, 1)} s / {format(duration / 1000)} s</span>
      </div>
      <div className="actions">
        <Badge tone={stageAt(capture, start + elapsed) === 'Fault window' ? 'danger' : 'good'}>{stageAt(capture, start + elapsed)}</Badge>
        <MetricSelect value={metric} onChange={setMetric}/>
        <label className="field">Replay speed<select value={speed} onChange={event => setSpeed(Number(event.target.value))}>
          <option value={1}>1×</option><option value={5}>5×</option><option value={10}>10×</option>
        </select></label>
      </div>
      <MetricChart capture={capture} metric={metric} service="all" stage="All" cursor={start + elapsed}/>
    </div>
  </Panel>;
}

export function Lab() {
  const { scenario, select } = useReplay();
  const archive = scenario.archive;
  return <>
    <Page title="Fault Laboratory" description="Replay controlled failures and recovery from six existing detector captures." action={<ScenarioSelect/>}/>
    <div className="scenario-grid" aria-label="Explore scenario">
      {data.scenarios.map(item => <button key={item.id} className="scenario-card" aria-pressed={item.id === scenario.id}
        onClick={() => select(item.id)}><strong>{scenarioName(item.id)}</strong>
        <span>{scenarios[item.id as keyof typeof scenarios][1]}</span></button>)}
    </div>
    <Playback key={scenario.id} capture={scenario.detector}/>
    <div className="content-grid"><Ranking scenario={scenario}/>
      <Panel title="Recorded detection and recovery" description={archive ? `${archive.id} · separate RCA trial` : 'Healthy control'}>
        <div className="panel-body stack">
          {archive ? <p>{archive.incidents.length} archived service incidents. Lifecycle status comes from the saved incident records.</p>
            : <p>The independent RCA control retained no incident snapshots.</p>}
          <p>Recovery stages show telemetry after the recorded reset. The rolling windows can retain earlier failures.</p>
          <div className="actions"><Destination to="/incidents">View incident archive</Destination>
            {scenario.report && <Destination to="/investigator">View verified evidence</Destination>}</div>
        </div>
      </Panel>
    </div>
  </>;
}
