import { type Metrics, type Model, type Provider, type RunPreview, type System, useResource, useWorkspace } from '../api';
import { Badge, CopyCode, Page, Panel, ResourceView, serviceLabel, Time } from '../ui';

export function Settings() {
  const { system } = useWorkspace();
  const provider = useResource<Provider>('/api/ai/provider', 12000);
  const models = useResource<Model>('/api/models', 10000);
  const { metrics: telemetry } = useWorkspace();
  const reports = useResource<RunPreview[]>('/api/ai/reports?limit=12&preview=true', 20000);
  const latestReport = reports.error ? undefined : reports.data?.find((run) => run.state === 'completed' && run.report)?.report;
  const health = useResource<{status: string}>('/api/health', 5000);
  return <Page title="Settings" description="Readiness and configuration for the local deployment.">
    <div className="content-grid">
      <Panel title="System & telemetry"><div className="panel-body stack">
        <div className="info-row">Backend <Badge tone={!health.error && health.data?.status === 'ok' ? 'good' : health.error ? 'danger' : 'neutral'}>{health.error ? 'Disconnected' : health.data?.status === 'ok' ? 'Connected' : 'Checking'}</Badge></div>
        <ResourceView resource={telemetry}>{(data) => <>
          <div className="info-row">Last Prometheus sample <Time value={data.sampled_at}/></div>
          {data.services.map((service) => <div className="info-row" key={service.service}>{serviceLabel(service.service)} scrape<Badge tone={service.scrape_up ? 'good' : 'warning'}>{service.scrape_up == null ? 'Unknown' : service.scrape_up ? 'Up' : 'Down'}</Badge></div>)}
        </>}</ResourceView>
        <ResourceView resource={system}>{(data) => <>
          <div className="info-row">Environment <span>{data.environment}</span></div><div className="info-row">Demo mode <Badge tone={data.demo_enabled ? 'warning' : 'neutral'}>{data.demo_enabled == null ? 'Unavailable' : data.demo_enabled ? 'Enabled' : 'Disabled'}</Badge></div>
        </>}</ResourceView>
      </div></Panel>
      <Panel title="Detection model"><ResourceView resource={models}>{(model) => <div className="panel-body stack">
        <div className="info-row">Isolation Forest <Badge tone={model.model_status === 'ready' ? 'good' : 'warning'}>{model.model_status}</Badge></div>
        <div className="info-row">Incident policy <strong>{model.primary}</strong></div><div className="info-row">Latest score <Time value={model.last_sample_at}/></div>
        <p className="mono">{model.model?.version ?? 'Model artifact unavailable'}</p>{model.last_collection_error && <p className="warning-text">{model.last_collection_error}</p>}
      </div>}</ResourceView></Panel>
      <Panel title="AI provider"><ResourceView resource={provider}>{(data) => <div className="panel-body stack">
        <div className="info-row">Configured mode <strong>{data.mode}</strong></div>
        <div className="info-row">Configuration <Badge tone={data.configured ? 'good' : 'warning'}>{data.configured ? 'Present' : 'Incomplete'}</Badge></div>
        <div className="info-row">Model <code>{data.model ?? '—'}</code></div>
        <div className="info-row">Latest report execution <strong>{latestReport?.execution_mode ?? 'Unavailable'}</strong></div>
        <p>{data.reason ?? (data.mode === 'deterministic' ? 'Reports render from archived evidence.' : 'Provider reachability is confirmed by a completed model-assisted report.')}</p>
      </div>}</ResourceView></Panel>
      <Panel title="Retrieval & retention"><ResourceView resource={system}>{(data) => <div className="panel-body stack">
        <div className="info-row">Semantic retrieval <Badge tone={data.knowledge?.ready ? 'good' : 'warning'}>{data.knowledge?.ready ? 'Ready' : data.knowledge ? 'Keyword fallback' : 'Unavailable'}</Badge></div>
        {data.knowledge?.embedding && <p className="mono">{data.knowledge.embedding}</p>}{data.knowledge?.fallback && <p>{data.knowledge.fallback}</p>}
        <div className="info-row">Observation retention <span>{data.retention.observations_hours == null ? 'Unknown' : `${data.retention.observations_hours} hours`}</span></div>
        <div className="info-row">Recovered investigations <span>Up to {data.retention.archive_limit}</span></div>
        <div className="info-row">Terminal report versions <span>Up to {data.retention.reports_limit}</span></div>
      </div>}</ResourceView></Panel>
    </div>
    <Panel title="Optional local Ollama setup" description="Use an installed local model. Keep cloud features disabled.">
      <div className="panel-body stack"><CopyCode code="OLLAMA_NO_CLOUD=1 ollama serve"/>
        <p>Set these values in your local .env and recreate the backend. Replace the model name with an installed model if needed.</p>
        <CopyCode code={'INCIDENTIQ_AI_PROVIDER=ollama\nINCIDENTIQ_AI_MODEL=llama3:latest'}/><CopyCode code="docker compose up -d --no-deps backend"/>
        <p>The report records the actual execution mode and token usage when the provider responds.</p>
      </div>
    </Panel>
  </Page>;
}
