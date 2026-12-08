import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Badge, Empty, Page, Panel, Time, format, serviceLabel } from '../ui';
import { architecture, benchmark, data, docs, project, type Evidence, type Scenario } from './data';
import { Destination, Ranking, ScenarioSelect, scenarioName, useReplay } from './components';

export function Incidents() {
  const { scenario } = useReplay();
  return <>
    <Page title="Incidents" description="Service alerts observed by the detector during independent RCA experiments." action={<ScenarioSelect/>}/>
    <IncidentArchive key={scenario.id} scenario={scenario}/>
  </>;
}

function IncidentArchive({ scenario }: { scenario: Scenario }) {
  const [query, setQuery] = useState('');
  const [service, setService] = useState('all');
  const [status, setStatus] = useState('all');
  const [ascending, setAscending] = useState(false);
  const [selection, setSelection] = useState<string>();
  const archive = scenario.archive;
  const rows = (archive?.incidents ?? []).filter(i =>
    (service === 'all' || i.service === service) && (status === 'all' || i.status === status) &&
    `${i.id} ${serviceLabel(i.service)} ${i.severity} ${i.status}`.toLowerCase().includes(query.trim().toLowerCase())
  ).sort((a, b) => (ascending ? 1 : -1) * a.detected.localeCompare(b.detected));
  const selected = rows.find(i => i.id === selection) ?? rows[0];
  return <>
    <Panel title="Recorded incident queue" description={`${archive?.id ?? scenario.rcaControl} · ${scenarioName(scenario.id)} · RCA capture`}>
      <div className="panel-body stack">
        <div className="actions">
          <label className="field">Search incidents<input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Alias, service or severity"/></label>
          <label className="field">Filter by service<select value={service} onChange={e => setService(e.target.value)}>
            <option value="all">All services</option>{architecture.map(s => <option key={s} value={s}>{serviceLabel(s)}</option>)}
          </select></label>
          <label className="field">Recorded state<select value={status} onChange={e => setStatus(e.target.value)}>
            <option value="all">All states</option><option value="active">Active</option><option value="recovered">Recovered</option>
          </select></label>
          <button className="button" onClick={() => setAscending(!ascending)}>{ascending ? 'Oldest first' : 'Newest first'}</button>
        </div>
        {rows.length ? <div className="incident-cards">{rows.map(i =>
          <button className="scenario-card" key={i.id} aria-pressed={selected?.id === i.id} onClick={() => setSelection(i.id)}>
            <strong>{i.id} · {serviceLabel(i.service)}</strong><span>{i.severity} severity · {i.status} at snapshot</span><Time value={i.detected}/>
          </button>)}</div> : <Empty>{archive ? 'No incidents match these filters.' : 'No recorded incident snapshots for this control.'}</Empty>}
      </div>
    </Panel>
    {selected && <div className="content-grid">
      <Panel title={`${selected.id} · ${serviceLabel(selected.service)}`} description="Detector alert and archive lifecycle">
        <div className="panel-body stack">
          <div className="actions"><Badge tone="danger">{selected.severity} severity</Badge>
            <Badge tone={selected.recovered ? 'good' : 'warning'}>{selected.status} at capture</Badge></div>
          <ol className="record-timeline"><li><strong>Detection</strong><Time value={selected.detected}/></li>
            <li><strong>Recovery</strong>{selected.recovered ? <Time value={selected.recovered}/> : 'Unavailable in the archived snapshot'}</li>
            {selected.recovered && <li><strong>Duration</strong>{format((Date.parse(selected.recovered) - Date.parse(selected.detected)) / 1000)} s</li>}
          </ol>
          <p>Archived threshold score {format(selected.score)} · {archive!.traces} sampled traces in this snapshot.</p>
          {scenario.report ? <><p>The public investigation uses an earlier snapshot of this RCA trial and can cover a different incident membership.</p>
            <Destination to="/investigator">Open recorded investigation</Destination></> : <p>No public report for this capture.</p>}
        </div>
      </Panel>
      <Ranking scenario={scenario}/>
    </div>}
  </>;
}

const workflow = [
  ['orchestration', 'Read incident context from the scoped archived investigation.'],
  ['metrics', 'Read bounded metric windows and anomaly scores.'],
  ['logs', 'Read bounded correlated log entries from the archive.'],
  ['traces', 'Read bounded sampled traces from the archive.'],
  ['graph_rca', 'Read observed dependencies and persisted candidate rankings.'],
  ['knowledge', 'Read related history and retrieve relevant runbooks.'],
  ['generation', 'Build canonical facts and recommendations. An optional provider can select highlight IDs from approved facts.'],
  ['verification', 'Validate facts and references against the baseline. Rejected drafts fall back to the deterministic report.'],
] as const;

function EvidenceDetails({ item }: { item: Evidence }) {
  return <div className="stack">
    <p><strong>{item.alias}</strong> · {item.kind} {item.service && `· ${serviceLabel(item.service)}`}</p>
    {item.timestamp && <Time value={item.timestamp}/>}
    {item.duration != null && <p>Span duration {format(item.duration, 3)} ms · {item.error ? 'Recorded error' : 'No recorded span error'} · {item.localOrigin ? 'Local-origin attribute present' : 'Local-origin attribute absent'}</p>}
    {item.kind === 'metric' && <p>5xx ratio {item.errorRatio == null ? 'Unavailable' : `${format(item.errorRatio * 100)}%`} · p95 {item.p95 == null ? 'Unavailable' : `${format(item.p95)} ms`}</p>}
  </div>;
}

export function Investigator() {
  const { scenario, select } = useReplay();
  const [node, setNode] = useState(0);
  const [replaying, setReplaying] = useState(false);
  const [reference, setReference] = useState<string>();
  const report = scenario.report;
  const item = report?.evidence.find(e => e.alias === reference);
  return <>
    <Page title="AI Investigator" description="Inspect the fixed LangGraph workflow and a verified deterministic investigation." action={<ScenarioSelect/>}/>
    <Panel title="Investigation workflow" description="Eight sequential nodes · START → orchestration → verification → END"
      action={<Badge tone="violet">LangGraph</Badge>}>
      <div className="panel-body stack">
        <div className="public-workflow">{workflow.map(([name], i) => <button key={name} className="scenario-card"
          aria-pressed={node === i} onClick={() => { setNode(i); setReplaying(false); }}>{name}</button>)}</div>
        <div className="workflow-detail"><strong>{workflow[node][0]}</strong><p>{workflow[node][1]}</p>
          {report && <small>Completed in the deterministic archive reproduction.</small>}</div>
        {report && <div className="actions">
          <button className="button" onClick={() => { setNode(0); setReplaying(true); }}>Replay recorded workflow</button>
          {replaying && <button className="button" disabled={node === report.steps.length - 1}
            onClick={() => setNode(node + 1)}>Next recorded step</button>}
          {replaying && <small role="status">Step {node + 1} of {report.steps.length} · recorded execution</small>}
        </div>}
        <p className="muted">The archived workflow allows up to eight read operations. Generation handles provider fallback inside the node and verification checks the resulting report.</p>
      </div>
    </Panel>
    {report ? <>
      <div className="detail-grid">
        <Panel title="Verified investigation" description={`${report.source} · first ranked snapshot · separate from ${scenario.detector.id}`}>
          <div className="panel-body stack">
            <div className="actions"><Badge tone="violet">{report.mode}</Badge><Badge tone="info">{report.quality} evidence</Badge></div>
            <h3>{report.cause ? `${serviceLabel(report.cause)} ranked first` : 'Attribution abstained'}</h3>
            <Time value={report.timestamp}/>
            <ul className="replay-facts">{report.facts.map(fact => <li key={fact.text}><p>{fact.text}</p>
              <div className="actions">{fact.references.map(ref => <button key={ref} className="button small"
                aria-label={`Inspect evidence ${ref}`} aria-controls="public-evidence" aria-pressed={ref === reference}
                onClick={() => setReference(ref)}>{ref}</button>)}</div></li>)}</ul>
          </div>
        </Panel>
        <div id="public-evidence"><Panel title="Evidence detail" description={`${report.evidence.length} public references · ${report.citationCount} citations in full report`}>
          <div className="panel-body" aria-live="polite">{item ? <EvidenceDetails item={item}/> : <Empty>Select a reference next to a verified fact.</Empty>}</div>
        </Panel></div>
      </div>
      <div className="content-grid">
        <Panel title="Retrieved guidance" description={`Archived reproduction used ${report.retrievalMode} retrieval · recommendations require manual review`}>
          <div className="panel-body stack">{report.recommendations.map(r => <div className="public-runbook" key={r.runbook}>
            <h3>{data.runbooks.find(x => x.id === r.runbook)?.title}</h3><p>{r.action}</p><p className="muted">{r.recovery}</p>
            <Destination to={`/knowledge?runbook=${r.runbook}`}>Read runbook</Destination>
          </div>)}</div>
        </Panel>
        <Panel title="Recorded execution" description={report.steps.join(' → ').replaceAll('_', ' ')}>
          <div className="panel-body stack">
            <dl className="public-facts">{report.tools.map(t => <div key={t.tool}><dt>{t.tool}</dt><dd>{t.items} items · {t.status}</dd></div>)}</dl>
            <p className="muted">Original per-report duration and version history are unavailable for this public excerpt.</p>
          </div>
        </Panel>
      </div>
    </> : <Panel title="Report unavailable" description="A public-safe verified report is available for the Inventory local errors experiment.">
      <div className="panel-body"><button className="button" onClick={() => { select('inventory_error'); setReference(undefined); }}>Open Inventory recording</button></div>
    </Panel>}
    <Panel title="Deterministic and Llama 3 reporting" description="Phase 6 paired evaluation on nine archives or modified cases">
      <div className="panel-body stack"><p>Local Llama 3 selected highlights from already verified facts. The deterministic workflow built the evidence and attribution in both configurations.</p>
        <dl className="public-facts">{Object.entries(benchmark.investigation.modes).map(([mode, m]) => <div key={mode}>
          <dt>{mode === 'deterministic' ? 'Deterministic' : 'Ollama-configured'}</dt>
          <dd>{format(m.median_ms < 1000 ? m.median_ms : m.median_ms / 1000)} {m.median_ms < 1000 ? 'ms' : 's'} median · {m.real_model_calls} model completions</dd>
        </div>)}</dl><Destination to="/evaluation">Review the paired evaluation</Destination></div>
    </Panel>
  </>;
}

export function Knowledge() {
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState('');
  const [service, setService] = useState('all');
  const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const results = data.runbooks.filter(r => (service === 'all' || (service === 'general' ? !r.services.length : r.services.includes(service))) &&
    tokens.every(token => [r.title, r.body, r.action, ...r.tags].join(' ').toLowerCase().includes(token)));
  const selected = results.find(r => r.id === params.get('runbook')) ?? results[0];
  return <>
    <Page title="Knowledge Base" description="Search reviewed IncidentIQ runbooks using local text matching."/>
    <div className="detail-grid">
      <Panel title="Runbook catalog" description={`${results.length} matching runbooks`}>
        <div className="panel-body stack">
          <div className="actions"><label className="field">Search runbooks<input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="e.g. PostgreSQL"/></label>
            <label className="field">Runbook scope<select value={service} onChange={e => setService(e.target.value)}>
              <option value="all">All scopes</option><option value="general">General</option>
              {architecture.map(s => <option key={s} value={s}>{serviceLabel(s)}</option>)}
            </select></label></div>
          {results.length > 0 ? results.map(r => <button key={r.id} className="scenario-card"
            aria-pressed={r.id === selected?.id} onClick={() => setParams({ runbook: r.id }, { replace: true })}>
            <strong>{r.title}</strong><span>{r.tags.join(' · ')}</span></button>) : <Empty>No runbooks match this search.</Empty>}
        </div>
      </Panel>
      <Panel title={selected?.title ?? 'Runbook detail'} description={selected ? 'IncidentIQ authored catalog · reviewed public excerpt' : undefined}>
        <div className="panel-body stack">{selected ? <>
          <p>{selected.body}</p><h3>Suggested review</h3><p>{selected.action}</p>
          <h3>Recovery verification</h3><p>{selected.recovery}</p>
        </> : <Empty>Choose a runbook to see its guidance.</Empty>}</div>
      </Panel>
    </div>
    <Panel title="How the local Hybrid RAG pipeline works" description="Architecture of the separately installed local system">
      <div className="panel-body stack">
        <div className="public-chain"><span>BM25 + MiniLM / FAISS</span><span>→ Reciprocal rank fusion</span><span>→ Citation validation</span></div>
        <dl className="public-facts">
          <div><dt>BM25</dt><dd>Ranks lexical matches using term frequency, rarity and document length.</dd></div>
          <div><dt>Semantic embeddings</dt><dd>MiniLM encodes queries and runbooks into 384-dimensional vectors.</dd></div>
          <div><dt>FAISS</dt><dd>Indexes document vectors and retrieves nearby embeddings.</dd></div>
          <div><dt>RRF</dt><dd>Combines rankings using reciprocal rank, independent of their raw score scales.</dd></div>
          <div><dt>Verification</dt><dd>Checks citations against the allowed evidence catalog and validates numerical claims deterministically.</dd></div>
        </dl>
        <p>The public catalog uses deterministic substring search. The Hybrid RAG benchmark is available in ML Evaluation.</p>
        <Destination to="/evaluation">Compare retrieval measurements</Destination>
      </div>
    </Panel>
  </>;
}

export function System() {
  return <>
    <Page title="Settings" description="Project information, operating modes and public provenance."/>
    <div className="content-grid">
      <Panel title="IncidentIQ" description="Agentic AIOps & Real-Time Root Cause Intelligence Platform">
        <div className="panel-body stack">
          <p>Read-only decision support for tracing failures through a controlled checkout lab.</p>
          <dl className="public-facts">
            <div><dt>Public mode</dt><dd>Static recorded replay on GitHub Pages</dd></div>
            <div><dt>Schema</dt><dd>{data.version}</dd></div><div><dt>Benchmarks</dt><dd>{data.benchmark}</dd></div>
            <div><dt>Public stack</dt><dd>React · TypeScript · Vite · React Flow</dd></div>
          </dl>
        </div>
      </Panel>
      <Panel title="System architecture" description="Configured checkout request path">
        <div className="panel-body stack">
          <div className="public-chain">{architecture.map((s, i) => <span key={s}>{i > 0 && '→ '}{serviceLabel(s)}</span>)}</div>
          <p>Prometheus, OpenTelemetry, Jaeger and structured logs feed FastAPI and SQLite. scikit-learn, NetworkX and LangGraph power detection, RCA and investigation.</p>
          <Destination to="/topology">Inspect observed dependency evidence</Destination>
        </div>
      </Panel>
      <Panel title="Operating modes" description="Public and local applications use separate entry points">
        <div className="panel-body stack">
          <h3>Public recorded dashboard</h3><p>Sanitized project evidence is bundled with the static build. Browser connections are blocked by CSP. No API keys, backend, ML inference, LLM generation or fault activation are required or available.</p>
          <h3>Local live dashboard</h3><p>The owned Docker Compose lab collects telemetry, scores anomalies and archives investigations. This mode has a separate local API and keeps lab controls in the terminal.</p>
        </div>
      </Panel>
      <Panel title="Provenance and limitations" description="Controlled experiments from December 2026">
        <div className="panel-body stack">
          <p>Detector and RCA captures are independently labelled. The public report reproduces one deterministic investigation from an earlier archived RCA snapshot. Raw trace IDs, private logs and source datasets stay outside the export.</p>
          <p>Instrumentation and a single lab topology limit the local RCA results. The external subset contains metrics only. Report duration and lifecycle closure are unavailable where archives omit them.</p>
          <div className="actions"><a href={project} className="button">GitHub repository ↗</a>
            <a href={docs('DEPLOYMENT')} className="button">Deployment guide ↗</a><a href={docs('FINAL_BENCHMARKS')} className="button">Benchmark methodology ↗</a></div>
        </div>
      </Panel>
    </div>
  </>;
}
