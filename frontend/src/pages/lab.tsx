import { Circle, FlaskConical, Play, ShieldCheck } from 'lucide-react';
import { useEffect, useState } from 'react';
import { type Current, type Log, type Model, type RunPreview, type Service, type Summary, type System, useResource, useWorkspace } from '../api';
import { Badge, CopyCode, Failure, Page, Panel, serviceLabel, TextLink, Time } from '../ui';

const scenarios: { key: string; name: string; service: Service; port: number; description: string }[] = [
  { key: 'gateway_error', name: 'Gateway local error', service: 'gateway', port: 8010, description: 'Return HTTP 503 from the gateway handler.' },
  { key: 'orders_error', name: 'Orders local error', service: 'orders', port: 8012, description: 'Return HTTP 503 from the orders handler.' },
  { key: 'inventory_error', name: 'Inventory local error', service: 'inventory', port: 8011, description: 'Return HTTP 503 from the inventory handler.' },
  { key: 'inventory_latency', name: 'Inventory latency increase', service: 'inventory', port: 8011, description: 'Slow the inventory request before its stock read.' },
  { key: 'database_query_error', name: 'Database query error', service: 'inventory', port: 8011, description: 'Run a read-only query that returns a PostgreSQL error.' },
];
type Observation = { since: number; healthy: boolean; fault: boolean; anomaly: boolean; incident: string | null; report: string | null; recovered: boolean };
const savedKey = 'incidentiq-demo-observation-v1';
function saved(): { index: number; observed: Observation } | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(savedKey) ?? 'null');
    return value?.observed?.since && Date.now() - value.observed.since < 3600000
      && Number.isInteger(value.index) && scenarios[value.index] ? value : null;
  } catch { return null; }
}
const initial = (): Observation => ({ since: Date.now(), healthy: false, fault: false, anomaly: false, incident: null, report: null, recovered: false });

export function Laboratory() {
  const [index, select] = useState(() => saved()?.index ?? 4);
  const scenario = scenarios[index];
  const { system } = useWorkspace();
  const current = useResource<Current>('/api/anomalies/current', 3500);
  const incidents = useResource<Summary[]>('/api/rca/incidents?limit=30', 5000);
  const reports = useResource<RunPreview[]>('/api/ai/reports?limit=10&preview=true', 6000);
  const checkout = useResource<Log[]>('/api/logs?service=gateway&limit=1', 3500);
  const [observed, record] = useState(() => saved()?.observed ?? initial());
  useEffect(() => { try { sessionStorage.setItem(savedKey, JSON.stringify({ index, observed })); } catch { /* Storage can be disabled. */ } }, [index, observed]);
  const model = useResource<Model>('/api/models', 15000);
  const primary = model.error ? undefined : model.data?.primary;
  const systemReady = system.data && !system.error;
  const labActive = systemReady && system.data!.lab[scenario.service]?.active;
  const labClear = systemReady && Object.values(system.data!.lab).every((item) => item !== null && !item.active);
  const baseline = current.data && !current.data.stale && !current.error && current.data.services.length === 3 &&
    current.data.services.every((item) => item.scores.find((score) => score.method === primary)?.state === 'normal');
  const lastCheckout = checkout.data?.[0];
  const successful = lastCheckout && !checkout.error && Date.now() - Date.parse(lastCheckout.timestamp) < 15000 && lastCheckout.status_code < 300;
  const currentAnomaly = current.data && !current.data.stale && !current.error &&
    current.data.services.some((item) => item.scores.some((score) => score.method === primary && score.state === 'anomalous'));
  const observedReport = reports.data?.find((run) => run.incident_id === observed.incident && run.state === 'completed' && run.report);
  useEffect(() => {
    record((previous) => {
      const fresh = incidents.data?.find((item) => Date.parse(item.investigated_at) >= previous.since &&
        item.impacted_services.includes(scenario.service) && item.status === 'ranked');
      const hasFault = previous.fault || Boolean(labActive);
      const incident = previous.incident || (hasFault ? fresh?.id ?? null : null);
      const recovered = incident && incidents.data?.find((row) => row.id === incident)?.recovery_status === 'recovered';
      const next = {
        ...previous, healthy: previous.healthy || (!hasFault && !!labClear && !!baseline && !!successful),
        fault: hasFault, anomaly: previous.anomaly || (hasFault && !!currentAnomaly),
        incident, report: previous.report || observedReport?.id || null,
        recovered: previous.recovered || (!!recovered && !!labClear && !!baseline && !!successful),
      };
      return Object.keys(next).every((key) => next[key as keyof Observation] === previous[key as keyof Observation]) ? previous : next;
    });
  }, [incidents.data, labActive, labClear, baseline, successful, currentAnomaly, observedReport?.id, scenario.service]);

  const activation = `curl --fail --silent --show-error -X POST http://127.0.0.1:${scenario.port}/lab/fault -H 'X-IncidentIQ-Demo: 1' -H 'Content-Type: application/json' -d '{"scenario":"${scenario.key}","duration_seconds":90}'`;
  const reset = `curl --fail --silent --show-error -X POST http://127.0.0.1:${scenario.port}/lab/reset -H 'X-IncidentIQ-Demo: 1'`;
  const stages = [
    ['Healthy', observed.healthy], ['Fault active', observed.fault], ['Anomaly detected', observed.anomaly],
    ['Root cause identified', !!observed.incident], ['Report validated', !!observed.report], ['Recovered', observed.recovered],
  ] as const;
  return <Page title="Failure laboratory" description="Controlled simulations for the owned local demo." action={<Badge tone={system.data?.demo_enabled && !system.error ? 'warning' : 'neutral'}>{system.error || system.data?.demo_enabled == null ? 'Demo status unavailable' : system.data.demo_enabled ? 'Local demo enabled' : 'Demo disabled'}</Badge>}>
    <div className="notice"><ShieldCheck size={18}/><span>Read-only browser observer. Fault activation and reset require the local terminal. Demo controls are off by default.</span></div>
    {(system.error || current.error) && <Failure message={system.error ?? current.error ?? ''} retry={system.error ? system.retry : current.retry}/>}
    <Panel title="Demonstration sequence" description="Milestones are derived from observations in this browser session." action={<button className="button" onClick={() => record(initial())}><Play size={14}/>Start observing</button>}>
      <ol className="workflow lab-steps">{stages.map(([name, done]) => <li key={name} className={done ? 'complete' : ''}><span>{done ? '✓' : <Circle size={12}/>}</span><strong>{name}</strong><small>{done ? 'Observed' : 'Awaiting evidence'}</small></li>)}</ol>
      <div className="panel-foot"><span>Observing since <Time value={observed.since}/></span><div className="actions">{observed.incident && <TextLink to={`/incidents/${observed.incident}`}>Root cause</TextLink>}
      {observed.incident && <TextLink to={`/investigator?incident=${observed.incident}${observed.report ? `&report=${observed.report}` : ''}`}>AI investigation</TextLink>}</div></div>
    </Panel>
    <div className="detail-grid"><Panel title="Scenario commands" description="90-second bounded activation">
      <div className="panel-body stack"><label className="field">Scenario<select value={index} onChange={(event) => { select(Number(event.target.value)); record(initial()); }}>{scenarios.map((item, i) => <option value={i} key={item.key}>{item.name}</option>)}</select></label>
        <p>{scenario.description}</p>
        <h4>Activate in terminal</h4><CopyCode code={activation}/>
        <h4>Reset in terminal</h4><CopyCode code={reset}/>
      </div>
    </Panel>
    <Panel title="Observed lab status" action={<FlaskConical size={17}/>}>
      <div className="panel-body stack">{['gateway','orders','inventory'].map((name) => {
        const state = systemReady && system.data!.lab[name];
        return <div className="info-row" key={name}><strong>{serviceLabel(name)}</strong>{state ? <Badge tone={state.active ? 'danger' : 'neutral'}>{state.active ? `Fault active · ${state.remaining_seconds}s` : state.demo_enabled ? 'Idle' : 'Disabled'}</Badge> : <Badge>Unavailable</Badge>}</div>;
      })}<div className="info-row"><strong>Latest checkout status</strong><Badge tone={successful ? 'good' : 'neutral'}>{checkout.error || !lastCheckout ? 'Unavailable' : `HTTP ${lastCheckout.status_code}`}</Badge></div>
      {lastCheckout && <p>Checkout observed <Time value={lastCheckout.timestamp}/>.</p>}</div>
    </Panel></div>
  </Page>;
}
