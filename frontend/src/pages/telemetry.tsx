import { Activity, ArrowDown, ArrowUpRight, ChartNoAxesCombined, CircleAlert, GitBranch, Layers3, Zap } from 'lucide-react';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { type Current, type Graph, type Log, type MetricKey, type Metrics, type Model, type RunPreview, type Scored, type Service, type ServiceMetrics, type Summary, type Trace, params, useResource, useWorkspace } from '../api';
import { aligned, Chart, metricLabels, palette } from '../charts';
import { Badge, Empty, Failure, format, LinkButton, methodLabel, Page, Panel, pct, ResourceView, ServiceName, serviceLabel, services, short, stamp, time, TextLink, Time } from '../ui';

const keys = Object.keys(metricLabels) as MetricKey[];
export function latest(metrics: Metrics, service: ServiceMetrics | undefined, key: MetricKey) {
  const stamp = Date.parse(metrics.sampled_at);
  return service?.[key]?.find((point) => Date.parse(point.timestamp) === stamp)?.value;
}
function MetricCard({ label, value, detail, icon: Icon, trend }: { label: string; value: React.ReactNode; detail: string; icon: typeof Activity; trend?: number[] }) {
  const extent = trend?.length ? Math.max(...trend) - Math.min(...trend) : 0;
  const coordinates = trend?.map((value, i) => `${i * 38 / Math.max(1, trend.length - 1)},${extent ? 23 - (value - Math.min(...trend)) / extent * 17 : 17}`).join(' ');
  return <article className="stat"><div className="stat-head"><span>{label}</span><Icon size={17}/></div>
    <div className="stat-value">{value}{coordinates && <svg viewBox="0 0 40 28" aria-hidden="true"><polyline points={coordinates} fill="none" stroke="var(--accent)" strokeWidth="1.4"/></svg>}</div>
    <div className="stat-detail">{detail}</div></article>;
}

export function GraphMini({ graph }: { graph: Graph }) {
  if (!graph.nodes.length) return <Empty>No components have been discovered.</Empty>;
  return <div className="mini-graph">
    {graph.nodes.map((node, i) => {
      const incoming = graph.edges.find((edge) => edge.source === graph.nodes[i - 1] && edge.target === node);
      return <div className="mini-item" key={node}>{i > 0 && <span className={`mini-edge ${incoming?.provenance ?? 'absent'}`} title={incoming?.provenance ?? 'No adjacent edge'}>{incoming ? '→' : '·'}</span>}
        <Link className="mini-node" to={`/topology?node=${encodeURIComponent(node)}`}><ServiceName name={node}/></Link></div>;
    })}
  </div>;
}

export function ServiceTable({ metrics, current, primary }: { metrics: Metrics; current?: Current; primary?: string }) {
  return <div className="table-scroll"><table><thead><tr><th scope="col">Service</th><th scope="col">Status</th><th scope="col">P95</th><th scope="col">5xx</th></tr></thead>
    <tbody>{metrics.services.map((row) => {
      const error = latest(metrics, row, 'error_ratio');
      const check = current?.services.find((entry) => entry.evidence.service === row.service)?.scores.find((entry) => entry.method === primary);
      const alert = !current?.stale && check?.state === 'anomalous';
      const text = row.scrape_up === false ? 'Scrape down' : row.scrape_up == null ? 'Unknown' : alert ? 'Anomalous' : error == null ? 'No samples' : !current || current.stale || !check ? 'Score unavailable' : check.state === 'normal' ? 'Reporting' : check.state.replaceAll('_', ' ');
      return <tr key={row.service}><th scope="row"><Link to={`/monitoring?service=${row.service}`}><ServiceName name={row.service}/></Link></th>
        <td><Badge tone={row.scrape_up === false || alert ? 'danger' : text === 'Reporting' ? 'good' : 'neutral'}>{text}</Badge></td>
        <td className="numeric">{format(latest(metrics, row, 'p95_ms'), 1)} <small>ms</small></td><td className="numeric">{pct(error)}</td></tr>;
    })}</tbody>
  </table></div>;
}

function MetricChart({ metrics, metric, window, selected }: { metrics: Metrics; metric: MetricKey; window: number; selected?: Service }) {
  const [label, unit] = metricLabels[metric];
  const series = metrics.services.filter((row) => !selected || row.service === selected).map((row, i) => ({
    label: serviceLabel(row.service), color: palette[i],
    points: aligned(row[metric], metrics.sampled_at, window, metrics.step_seconds, metric === 'error_ratio' ? 100 : 1),
  }));
  return <Chart series={series} unit={unit} label={label} height={225}/>;
}

function RecentIncidents({ rows }: { rows: Summary[] }) {
  if (!rows.length) return <Empty>No correlated incidents recorded.</Empty>;
  return <ul className="timeline recent">{rows.slice(0, 4).map((row) => <li key={row.id}>
    <Link to={`/incidents/${row.id}`}><strong>{row.leading_candidate ? `${serviceLabel(row.leading_candidate)} investigation` : 'Evidence review'}</strong><ArrowUpRight size={14}/></Link>
    <small>INC-{short(row.id)} · <Time value={row.investigated_at}/></small>
    <Badge dot={false} tone={row.recovery_status === 'active' ? 'danger' : 'good'}>{row.recovery_status}</Badge>
  </li>)}</ul>;
}

export function Overview() {
  const { metrics } = useWorkspace();
  const graph = useResource<Graph>('/api/rca/graph', 10000);
  const current = useResource<Current>('/api/anomalies/current', 5000);
  const model = useResource<Model>('/api/models', 15000);
  const active = useResource<Summary[]>('/api/rca/incidents?status=active&limit=50', 8000);
  const recovered = useResource<Summary[]>('/api/rca/incidents?status=recovered&limit=50', 15000);
  const recent = useResource<Summary[]>('/api/rca/incidents?limit=6', 8000);
  const reports = useResource<RunPreview[]>('/api/ai/reports?limit=12&preview=true', 12000);
  const history = useResource<Scored[]>('/api/anomalies/history?service=gateway&limit=24', 10000);
  const [metric, select] = useState<MetricKey>('requests_per_second');
  const [window, setWindow] = useState(120);
  const gateway = metrics.data?.services.find((row) => row.service === 'gateway');
  const completed = reports.data?.find((row) => row.state === 'completed' && row.report);
  const components = graph.data?.nodes.length;
  const last = (key: MetricKey) => metrics.data && latest(metrics.data, gateway, key);
  return <Page title="Infrastructure overview" description="Live checkout telemetry and incident intelligence." action={
    <LinkButton to="/monitoring">Live monitoring</LinkButton>
  }>
    {metrics.error && <Failure message={metrics.error} retry={metrics.retry}/>}
    <div className="stats-grid">
      <MetricCard label="Monitored components" value={components ?? '—'} detail={graph.data ? `${graph.data.nodes.filter((name) => graph.data!.node_kinds[name] === 'service').length} HTTP services · ${graph.data.nodes.filter((name) => graph.data!.node_kinds[name] === 'database').length} database` : 'Topology feed unavailable'} icon={Layers3}/>
      <MetricCard label="Active correlated incidents" value={active.data && !active.error ? active.data.length === 50 ? '50+' : active.data.length : '—'} detail={recovered.data && !recovered.error ? `${recovered.data.length === 50 ? '50+' : recovered.data.length} recovered in archive` : 'Recovery archive unavailable'} icon={CircleAlert}/>
      <MetricCard label="Request rate" value={<>{format(last('requests_per_second'))} <small>req/s</small></>} detail="Gateway · rolling window" icon={Activity} trend={gateway?.requests_per_second.flatMap((p) => p.value == null ? [] : [p.value])}/>
      <MetricCard label="P95 latency" value={<>{format(last('p95_ms'), 1)} <small>ms</small></>} detail={last('error_ratio') == null ? 'Gateway · 5xx unavailable' : `Gateway · ${pct(last('error_ratio'))} HTTP 5xx`} icon={Zap}/>
    </div>
    <div className="overview-grid">
      <Panel title="Traffic & performance" description={metrics.data ? `Prometheus · ${metrics.data.window_seconds}s rolling windows` : 'Prometheus telemetry'} action={<div className="segmented" aria-label="Chart window">
        {[60, 120].map((value) => <button key={value} aria-pressed={window === value} onClick={() => setWindow(value)}>{value === 60 ? '1 min' : '2 min'}</button>)}</div>}>
        <div className="tabs padded" aria-label="Metric">{keys.map((key) => <button key={key} aria-pressed={key === metric} onClick={() => select(key)}>{metricLabels[key][0]}</button>)}</div>
        <ResourceView resource={metrics}>{(data) => <MetricChart metrics={data} metric={metric} window={window}/>}</ResourceView>
      </Panel>
      <Panel title="Service health" description="Current detector scores · independent of incident lifecycle" action={<TextLink to="/monitoring">Details</TextLink>}>
        <ResourceView resource={metrics}>{(data) => <ServiceTable metrics={data} current={current.error ? undefined : current.data} primary={model.error ? undefined : model.data?.primary}/>}</ResourceView>
        <div className="panel-foot"><span><ChartNoAxesCombined size={15}/> Isolation Forest</span>{model.data ? <Badge tone={model.data.model_status === 'ready' ? 'good' : 'warning'}>{model.data.model_status}</Badge> : <Badge>Unavailable</Badge>}</div>
        <div className="panel-foot muted"><span>Incident policy</span><strong>{model.data ? methodLabel(model.data.primary) : '—'}</strong></div>
      </Panel>
      <Panel title="Dependency topology" description={graph.data ? `${graph.data.edges.filter((edge) => edge.provenance === 'observed').length} observed relationships` : 'Trace-derived relationships'} action={<TextLink to="/topology">Explore graph</TextLink>}>
        <ResourceView resource={graph}>{(data) => <GraphMini graph={data}/>}</ResourceView>
      </Panel>
      <Panel title="Recent incidents" description="Correlated investigations" action={<TextLink to="/incidents">View all</TextLink>}>
        <ResourceView resource={recent}>{(rows) => <RecentIncidents rows={rows}/>}</ResourceView>
      </Panel>
      <Panel title="Anomaly score" description="Gateway · threshold detector" action={<TextLink to="/monitoring?service=gateway">Inspect</TextLink>}>
        <ResourceView resource={history}>{(rows) => <AnomalyChart rows={rows} method="threshold" height={185} step={model.data?.step_seconds ?? metrics.data?.step_seconds}/>}</ResourceView>
      </Panel>
      <Panel title="Latest validated report" description="AI Investigator" action={<TextLink to="/investigator">Open</TextLink>}>
        <ResourceView resource={reports}>{() => completed?.report ? <div className="report-preview">
          <Badge tone="good">{completed.report.execution_mode === 'deterministic' ? 'Deterministic' : 'LLM-assisted'}</Badge>
          <h3>{completed.report.probable_cause ? serviceLabel(completed.report.probable_cause) : 'Insufficient evidence'}</h3>
          <p>{completed.report.summary[0]?.text ?? 'No verified summary claims.'}</p>
          <TextLink to={`/investigator?incident=${completed.incident_id}&report=${completed.id}`}>View report</TextLink>
        </div> : <Empty>No completed reports yet.</Empty>}</ResourceView>
      </Panel>
    </div>
  </Page>;
}

export function AnomalyChart({ rows, method, height = 205, step }: { rows: Scored[]; method: string; height?: number; step?: number }) {
  const value = (row: Scored, key: 'threshold' | 'score') => row.scores.find((score) => score.method === method)?.[key] ?? null;
  const actual = rows.map((row) => ({ timestamp: row.evidence.timestamp, row }));
  const points = (key: 'threshold' | 'score') => actual.flatMap(({ timestamp, row }, i) => {
    const previous = i > 0 ? Date.parse(actual[i - 1].timestamp) : null;
    return [...(step && previous != null && Date.parse(timestamp) - previous > step * 1000 ? [{ timestamp: new Date(previous + step * 1000).toISOString(), value: null }] : []),
      { timestamp, value: value(row, key) }];
  });
  return <Chart height={height} label={methodLabel(method)} unit="score" series={[
    { label: methodLabel(method), points: points('score'), color: palette[0] },
    { label: 'Alert threshold', points: points('threshold'), color: palette[3], dashed: true },
  ]}/>;
}

export function Monitoring() {
  const [search, update] = useSearchParams();
  const selected = services.includes(search.get('service') as Service) ? search.get('service') as Service : 'gateway';
  const { metrics } = useWorkspace();
  const model = useResource<Model>('/api/models', 12000);
  const current = useResource<Current>('/api/anomalies/current', 5000);
  const history = useResource<Scored[]>(params('/api/anomalies/history', { service: selected, limit: 120 }), 8000);
  const logs = useResource<Log[]>(params('/api/logs', { service: selected, limit: 30 }), 6500);
  const traces = useResource<Trace[]>(params('/api/traces', { service: selected, limit: 10 }), 8000);
  const [method, setMethod] = useState('threshold');
  const [errors, setErrors] = useState(false);
  const [trace, setTrace] = useState<string | null>(null);
  return <Page title="Live monitoring" description="Service metrics, detection scores, and request evidence." action={
    <label className="field inline">HTTP service<select value={selected} onChange={(event) => { update({ service: event.target.value }); setTrace(null); }}>{services.map((name) => <option key={name} value={name}>{serviceLabel(name)}</option>)}</select></label>
  }>
    <div className="context-bar"><Badge tone={metrics.error ? 'warning' : metrics.data ? 'good' : 'neutral'}>{metrics.error ? 'Telemetry unavailable' : metrics.data ? 'Prometheus reporting' : 'Awaiting samples'}</Badge>
      {current.data?.stale && <Badge tone="warning">Anomaly samples stale</Badge>}
      <span>Sampled <Time value={metrics.data?.sampled_at}/></span><span>2 minute metric window</span></div>
    <div className="metric-grid">{keys.map((metric) => <Panel key={metric} title={metricLabels[metric][0]}><ResourceView resource={metrics}>{(data) => <MetricChart metrics={data} metric={metric} window={120} selected={selected}/>}</ResourceView></Panel>)}</div>
    <Panel title="Anomaly score timeline" description={model.data ? `Latest stored samples · ${model.data.step_seconds}s cadence` : 'Latest stored scores'} action={<label className="field inline">Detector<select value={method} onChange={(event) => setMethod(event.target.value)}>
      {['threshold','z_score','ewma','isolation_forest'].map((value) => <option key={value} value={value}>{methodLabel(value)}</option>)}</select></label>}>
      <ResourceView resource={history}>{(rows) => <AnomalyChart rows={rows} method={method} step={model.data?.step_seconds}/>}</ResourceView>
    </Panel>
    <div className="content-grid monitoring-evidence">
      <Panel title="Structured logs" description="Latest 30 request events" action={<label className="check"><input type="checkbox" checked={errors} onChange={(event) => setErrors(event.target.checked)}/>Errors only</label>}>
        <ResourceView resource={logs}>{(rows) => {
          const shown = rows.filter((row) => !errors || row.status_code >= 500);
          return shown.length ? <div className="table-scroll log-scroll"><table><thead><tr><th scope="col">UTC <ArrowDown size={12}/></th><th scope="col">Status</th><th scope="col">Request</th><th scope="col">Duration</th><th scope="col">Trace</th></tr></thead>
            <tbody>{shown.map((row) => <tr key={row.span_id}><td>{time(row.timestamp)}</td><td><Badge dot={false} tone={row.status_code >= 500 ? 'danger' : 'good'}>{row.status_code}</Badge></td><td>{row.path}</td><td>{format(row.duration_ms)} ms</td><td><a className="mono" href={`http://127.0.0.1:16686/trace/${row.trace_id}`}>{short(row.trace_id)}</a></td></tr>)}</tbody></table></div> : <Empty>No matching log events.</Empty>;
        }}</ResourceView>
      </Panel>
      <Panel title="Distributed traces" description="Recent Jaeger trace summaries" action={<GitBranch size={17}/>}>
        <ResourceView resource={traces}>{(rows) => rows.length ? <ul className="trace-list">{rows.map((row) => <li key={row.trace_id}><button onClick={() => setTrace(trace === row.trace_id ? null : row.trace_id)} aria-expanded={trace === row.trace_id}>
          <code>{short(row.trace_id)}</code><span>{row.span_count} spans · {stamp(row.started_at)}</span><ArrowUpRight size={15}/></button>
          {trace === row.trace_id && <div className="trace-detail"><span>{row.services.join(', ')}</span><a href={`http://127.0.0.1:16686/trace/${row.trace_id}`}>Inspect spans in Jaeger <ArrowUpRight size={13}/></a></div>}
        </li>)}</ul> : <Empty>No recent traces.</Empty>}</ResourceView>
      </Panel>
    </div>
  </Page>;
}
