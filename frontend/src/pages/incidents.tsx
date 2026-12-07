import { ArrowDownWideNarrow, ArrowUpRight, Search } from 'lucide-react';
import { useMemo, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { type Candidate, type Citation, type Incident, type Investigation, type RunPreview, type Summary, useResource } from '../api';
import { Badge, Empty, format, LinkButton, Page, Panel, pct, ResourceView, serviceLabel, services, short, TextLink, Time } from '../ui';

export function EvidenceLinks({ ids, citations, choose }: { ids: string[]; citations: Citation[]; choose: (entry: Citation) => void }) {
  return ids.length ? <div className="evidence-links">{ids.map((id) => {
    const found = citations.find((entry) => entry.id === id);
    return found ? <button key={id} className="evidence-link" onClick={() => choose(found)} title={id}>{found.kind} · {id.split(':').at(-1)?.slice(0, 8)}</button>
      : <span className="badge" key={id}>Evidence unavailable</span>;
  })}</div> : <p className="muted">None archived.</p>;
}

export function EvidenceDetail({ selected, dismiss }: { selected: Citation | null; dismiss: () => void }) {
  return selected && <div className="evidence-detail" role="region" aria-label="Selected evidence">
    <div><Badge tone="info">{selected.kind}</Badge><button className="button small" onClick={dismiss}>Close evidence</button></div>
    <code>{selected.id}</code><p>{selected.description ?? selected.detail}</p>
    {selected.timestamp && <p><Time value={selected.timestamp}/></p>}
    {selected.trace_id && <a className="text-link" href={`http://127.0.0.1:16686/trace/${selected.trace_id}`}>Open in Jaeger <ArrowUpRight size={14}/></a>}
  </div>;
}

export function Candidates({ candidates, citations, choose }: { candidates: Candidate[]; citations: Citation[]; choose: (entry: Citation) => void }) {
  return candidates.length ? <ol className="candidate-list">{candidates.map((candidate) => <li key={candidate.service}>
    <div className="candidate-title"><strong>{serviceLabel(candidate.service)}</strong><Badge dot={false}>{candidate.quality} evidence</Badge><span>Heuristic {format(candidate.score)}</span></div>
    <details><summary>Supporting and contradictory evidence</summary>
      <h4>Supporting</h4><EvidenceLinks ids={candidate.supporting} citations={citations} choose={choose}/>
      <h4>Contradictory</h4><EvidenceLinks ids={candidate.contradictory} citations={citations} choose={choose}/>
    </details></li>)}</ol> : <Empty>No hypotheses are available.</Empty>;
}

export function IncidentTimeline({ rows }: { rows: Incident[] }) {
  const events = rows.flatMap((row) => [{ service: row.service, time: row.detected_at, state: 'Detected', id: row.id },
    ...(row.recovered_at ? [{ service: row.service, time: row.recovered_at, state: 'Recovered', id: row.id }] : [])]);
  return events.length ? <ol className="timeline">{events.sort((a,b) => Date.parse(a.time) - Date.parse(b.time)).map((event) =>
    <li key={event.id + event.state}><strong>{event.state} · {serviceLabel(event.service)}</strong><small><Time value={event.time}/></small></li>)}</ol> : <Empty>No timeline events.</Empty>;
}

export function Incidents() {
  const { id } = useParams();
  return id ? <IncidentDetail id={id}/> : <Queue/>;
}

function Queue() {
  const [params, setParams] = useSearchParams();
  const status = params.get('status') === 'active' ? 'active' : params.get('status') === 'recovered' ? 'recovered' : 'all';
  const grouped = useResource<Summary[]>(`/api/rca/incidents?limit=50${status === 'all' ? '' : `&status=${status}`}`, 9000);
  const members = useResource<Incident[]>('/api/incidents?limit=500', 15000);
  const [query, search] = useState('');
  const [service, selectService] = useState('');
  const [severity, selectSeverity] = useState('');
  const [sort, order] = useState('new');
  const index = useMemo(() => new Map(members.data?.map((incident) => [incident.id, incident])), [members.data]);
  const severityFor = (row: Summary) => {
    const known = row.incident_ids.map((id) => index.get(id)?.severity);
    return known.includes('high') ? 'high' : known.includes('medium') ? 'medium' : null;
  };
  const filtered = grouped.data?.filter((row) => {
    return (!service || row.impacted_services.includes(service) || row.leading_candidate === service)
      && (!severity || severityFor(row) === severity)
      && [row.id, row.leading_candidate ?? '', ...row.impacted_services].join(' ').toLowerCase().includes(query.trim().toLowerCase());
  }).sort((a, b) => sort === 'old' ? Date.parse(a.investigated_at) - Date.parse(b.investigated_at) : Date.parse(b.investigated_at) - Date.parse(a.investigated_at));
  return <Page title="Incidents" description="Correlated service incidents and their recovery history.">
    <Panel title="Incident queue" description="Up to 50 correlated records per view">
      <div className="tabs padded" aria-label="Incident status">{['all','active','recovered'].map((state) => <button key={state} aria-pressed={status === state}
        onClick={() => setParams(state === 'all' ? {} : { status: state })}>{state === 'all' ? 'All incidents' : state[0].toUpperCase() + state.slice(1)}</button>)}</div>
      <div className="filters padded">
        <label className="field search-field"><span className="sr-only">Search incidents</span><Search size={16}/><input placeholder="Search ID or service…" value={query} onChange={(event) => search(event.target.value)}/></label>
        <label className="field inline">Service<select value={service} onChange={(event) => selectService(event.target.value)}><option value="">All</option>{[...services, 'postgres'].map((name) => <option key={name} value={name}>{serviceLabel(name)}</option>)}</select></label>
        <label className="field inline">Severity<select value={severity} onChange={(event) => selectSeverity(event.target.value)}><option value="">All</option><option value="high">High</option><option value="medium">Medium</option></select></label>
        <label className="field inline"><ArrowDownWideNarrow size={15}/><span className="sr-only">Sort incidents</span><select value={sort} onChange={(event) => order(event.target.value)}><option value="new">Newest first</option><option value="old">Oldest first</option></select></label>
      </div>
      {members.error && <p className="inline-note">Some service severity details are unavailable.</p>}
      <ResourceView resource={grouped}>{() => filtered?.length ? <div className="table-scroll"><table>
        <thead><tr><th scope="col">Incident</th><th scope="col">Status</th><th scope="col">Severity</th><th scope="col">Impacted services</th><th scope="col">Lead candidate</th><th scope="col">Investigated</th></tr></thead>
        <tbody>{filtered.map((row) => <tr key={row.id}><th scope="row"><Link className="text-link" to={`/incidents/${row.id}`}>INC-{short(row.id)} <ArrowUpRight size={13}/></Link></th>
          <td><Badge tone={row.recovery_status === 'active' ? 'danger' : 'good'}>{row.recovery_status}</Badge></td>
          <td>{severityFor(row) ? <Badge tone={severityFor(row) === 'high' ? 'danger' : 'warning'} dot={false}>{severityFor(row)}</Badge> : '—'}</td>
          <td>{row.impacted_services.map(serviceLabel).join(', ')}</td><td>{row.leading_candidate ? serviceLabel(row.leading_candidate) : 'Insufficient evidence'}</td>
          <td><Time value={row.investigated_at}/></td></tr>)}</tbody></table></div> : <Empty>No incidents match this view.</Empty>}</ResourceView>
    </Panel>
  </Page>;
}

function IncidentDetail({ id }: { id: string }) {
  const item = useResource<Investigation>(`/api/rca/incidents/${encodeURIComponent(id)}`, 8500);
  const runs = useResource<RunPreview[]>(`/api/ai/reports?incident_id=${encodeURIComponent(id)}&limit=10&preview=true`, 15000);
  const [evidence, select] = useState<Citation | null>(null);
  return <Page title={`Incident INC-${short(id)}`} description="Detection evidence, correlated services, and recovery." action={<div className="actions"><LinkButton to="/incidents">Incident queue</LinkButton><LinkButton to={`/investigator?incident=${id}`}>Investigate</LinkButton></div>}>
    <ResourceView resource={item}>{(data) => <>
      <div className="context-bar"><Badge tone={data.recovery_status === 'active' ? 'danger' : 'good'}>{data.recovery_status}</Badge><span>Opened <Time value={data.created_at}/></span><span>Recovered <Time value={data.recovered_at}/></span><code>{data.id}</code></div>
      <div className="detail-grid">
        <Panel title="Associated service incidents" description="Phase 2 detection records"><div className="table-scroll"><table><thead><tr><th scope="col">ID</th><th scope="col">Service</th><th scope="col">Severity</th><th scope="col">5xx at detection</th><th scope="col">Status</th><th scope="col">Recovery</th></tr></thead>
          <tbody>{data.incidents.map((row) => <tr key={row.id}><th scope="row" title={row.id}>{short(row.id)}</th><td>{serviceLabel(row.service)}</td><td>{row.severity}</td><td>{pct(row.evidence.error_ratio)}</td><td>{row.status}</td><td><Time value={row.recovered_at}/></td></tr>)}</tbody></table></div></Panel>
        <Panel title="Incident timeline"><IncidentTimeline rows={data.incidents}/></Panel>
        <Panel title="Ranked root cause candidates" description={data.status === 'ranked' ? 'Hybrid heuristic ordering' : 'Insufficient evidence for attribution'}>
          <Candidates candidates={data.rankings.find((ranking) => ranking.method === 'hybrid')?.candidates ?? []} citations={data.evidence} choose={select}/>
          <EvidenceDetail selected={evidence} dismiss={() => select(null)}/>
        </Panel>
        <Panel title="Investigation history" action={<TextLink to={`/topology?incident=${id}`}>Propagation</TextLink>}>
          <ResourceView resource={runs}>{(versions) => versions.length ? <ul className="timeline">{versions.map((run) => <li key={run.id}><Link to={`/investigator?incident=${id}&report=${run.id}`}>Version {run.version} · {run.state}</Link><small><Time value={run.created_at}/></small></li>)}</ul> : <Empty>No AI reports for this incident.</Empty>}</ResourceView>
        </Panel>
      </div>
    </>}</ResourceView>
  </Page>;
}
