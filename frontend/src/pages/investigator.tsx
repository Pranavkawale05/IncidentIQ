import { useEffect, useRef, useState } from 'react';
import { BrainCircuit, Check, Circle, FileDown, GitBranch, Play, RefreshCw } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { type Citation, type Fact, type Provider, type Report, type Run, type RunPreview, type Summary, params, request, useResource } from '../api';
import { Badge, Empty, Failure, format, methodLabel, Page, Panel, ResourceView, serviceLabel, short, Time } from '../ui';
import { Candidates, EvidenceDetail, EvidenceLinks } from './incidents';

const steps = [['orchestration','Orchestration'], ['metrics','Metrics'], ['logs','Logs'], ['traces','Traces'], ['graph_rca','Graph RCA'], ['knowledge','Retrieval'], ['generation','Report'], ['verification','Verification']] as const;

function Workflow({ run }: { run: Run | undefined }) {
  const next = run && (run.state === 'running' || run.state === 'queued') ? steps.find(([key]) => !run.steps.includes(key))?.[0] : null;
  return <ol className="workflow" aria-label="LangGraph workflow">{steps.map(([key, label]) => {
    const done = !!run?.steps.includes(key);
    return <li key={key} className={done ? 'complete' : next === key ? 'current' : ''}>
      <span>{done ? <Check size={14}/> : <Circle size={12}/>}</span>
      <strong>{label}</strong><small>{done ? 'Completed' : next === key ? 'Next pending' : 'Pending'}</small>
    </li>;
  })}</ol>;
}

function Claims({ facts, report, choose }: { facts: Fact[]; report: Report; choose: (citation: Citation) => void }) {
  return facts.length ? <ul className="claims">{facts.map((fact) => <li key={fact.id}>
    <p>{fact.text}</p><EvidenceLinks ids={fact.references} citations={report.citations} choose={choose}/>
  </li>)}</ul> : <Empty>No verified statements in this section.</Empty>;
}

function ReadReport({ report, elapsed }: { report: Report; elapsed: number | null }) {
  const [selected, choose] = useState<Citation | null>(null);
  const ranking = report.hypotheses.find((item) => item.method === 'hybrid');
  const pick = (citation: Citation) => {
    choose(citation);
    window.requestAnimationFrame(() => document.getElementById('inspector-evidence')?.scrollIntoView({ block: 'nearest' }));
  };
  return <article className="printed-report">
    <div className="context-bar print-show"><span>IncidentIQ investigation</span><span>{report.investigation_id}</span><Time value={report.generated_at}/></div>
    <Panel title="Executive summary" action={<Badge tone={report.evidence_quality === 'strong' ? 'good' : 'warning'}>{report.evidence_quality === 'strong' ? 'Strong evidence' : 'Insufficient evidence'}</Badge>}>
      <div className="report-head"><BrainCircuit size={21}/><div><small>Probable root cause</small><strong>{report.probable_cause ? serviceLabel(report.probable_cause) : 'Insufficient evidence'}</strong></div>
        <div className="report-meta"><Badge tone="info">{report.execution_mode === 'deterministic' ? 'Deterministic' : 'LLM-assisted'}</Badge>
        {report.model && <span>{report.model}</span>}{elapsed !== null && <span>{format(elapsed, 1)} ms workflow</span>}
        {report.usage && <span>{format(report.usage.input_tokens, 0)} input · {format(report.usage.output_tokens, 0)} output tokens</span>}</div>
      </div>
      {report.provider_note && <p className="inline-note">{report.provider_note}</p>}
      <Claims facts={report.summary} report={report} choose={pick}/>
      <div className="panel-foot"><span>Affected services</span><strong>{report.affected_services.map(serviceLabel).join(', ') || '—'}</strong></div>
    </Panel>
    <div id="inspector-evidence"><EvidenceDetail selected={selected} dismiss={() => choose(null)}/></div>
    <div className="content-grid">
      <Panel title="Ranked candidates" description={ranking?.status === 'ranked' ? 'Hybrid scores are heuristics.' : 'Evidence is insufficient for attribution.'}>
        <Candidates candidates={ranking?.candidates ?? []} citations={report.citations} choose={pick}/>
      </Panel>
      <Panel title="Evidence assessment">
        <div className="panel-body stack"><h4>Supporting evidence</h4><EvidenceLinks ids={report.supporting} citations={report.citations} choose={pick}/>
          <h4>Contradictory evidence</h4><EvidenceLinks ids={report.contradictory} citations={report.citations} choose={pick}/>
          <h4>Missing information and limitations</h4>{[...report.missing, ...report.limitations].map((note) => <p key={note}>{note}</p>)}</div>
      </Panel>
      <Panel title="Failure propagation" action={<GitBranch size={16}/>}>
        {report.propagation_evidence?.length ? <Claims facts={report.propagation_evidence} report={report} choose={pick}/>
          : report.propagation.length ? <ul className="claims">{report.propagation.map((path) => <li key={path.join('-')}>{path.map(serviceLabel).join(' → ')}</li>)}</ul>
            : <Empty>No propagation path resolved.</Empty>}
      </Panel>
      <Panel title="Incident timeline"><Claims facts={report.timeline} report={report} choose={pick}/></Panel>
      <Panel title="Retrieved runbooks" action={<Badge tone="info">{report.retrieval.mode === 'hybrid' ? 'Hybrid retrieval' : methodLabel(report.retrieval.mode)}</Badge>}>
        {report.retrieval.fallback && <p className="inline-note">{report.retrieval.fallback}</p>}
        <ul className="claims">{report.retrieval.hits.map(({ document, excerpt }) => <li key={document.id}>
          <strong>{document.title}</strong><small>{document.id} · v{document.version} · {document.source}</small><p>{excerpt}</p>
          <EvidenceLinks ids={[document.id]} citations={report.citations} choose={pick}/>
        </li>)}</ul>{!report.retrieval.hits.length && <Empty>No runbooks matched.</Empty>}
      </Panel>
      <Panel title="Remediation & recovery" description="Recommendations require manual review.">
        <ul className="claims">{report.recommendations.map((item) => <li key={item.document_id}><strong>{item.action}</strong><p>{item.recovery_check}</p>
          <EvidenceLinks ids={[item.document_id]} citations={report.citations} choose={pick}/></li>)}</ul>
        {!report.recommendations.length && <Empty>No cited recommendations.</Empty>}
      </Panel>
      <Panel title="Related historical investigations" description="Reviewed incident archive">
        {report.history.length ? <ul className="claims">{report.history.map((item) => <li key={item.id}><Link className="text-link" to={`/incidents/${item.id}`}>INC-{short(item.id)} · {item.probable_cause ? serviceLabel(item.probable_cause) : 'Cause unresolved'}</Link><small><Time value={item.recovered_at}/></small></li>)}</ul> : <Empty>No reviewed related cases.</Empty>}
      </Panel>
    </div>
    <section className="print-show print-sources"><h2>Evidence citations</h2><ol>{report.citations.map((item) => <li key={item.id}><b>{item.id}</b> · {item.detail}</li>)}</ol></section>
  </article>;
}

export function Investigator() {
  const [query, setQuery] = useSearchParams();
  const incidents = useResource<Summary[]>('/api/rca/incidents?limit=50', 10000);
  const provider = useResource<Provider>('/api/ai/provider', 20000);
  const incident = query.get('incident') ?? incidents.data?.[0]?.id ?? '';
  const picked = query.get('report');
  const history = useResource<RunPreview[]>(incident ? params('/api/ai/reports', { incident_id: incident, limit: 15, preview: 'true' }) : null, 6000);
  const reportId = picked ?? history.data?.[0]?.id;
  const [submitted, setSubmitted] = useState<Run>();
  const submittedRun = submitted?.incident_id === incident && submitted.id === reportId ? submitted : undefined;
  const summary = history.data?.find((entry) => entry.id === reportId) ?? submittedRun;
  const run = useResource<Run>(reportId ? `/api/ai/reports/${encodeURIComponent(reportId)}` : null, summary && ['failed','completed'].includes(summary.state) ? 0 : 1200);
  const active = (run.data?.incident_id === incident ? run.data : undefined) ?? (summary && { ...summary, report: null });
  const controller = useRef<AbortController | null>(null);
  const [busy, mark] = useState(false);
  const [error, fail] = useState('');
  useEffect(() => () => controller.current?.abort(), [incident]);

  async function generate(regenerate: boolean) {
    if (!incident || busy) return;
    const pending = new AbortController();
    controller.current = pending;
    mark(true); fail('');
    try {
      const response = await request<Run>(`/api/ai/incidents/${encodeURIComponent(incident)}/reports`, AbortSignal.any([pending.signal, AbortSignal.timeout(8000)]), { regenerate });
      if (pending.signal.aborted) return;
      setSubmitted(response);
      setQuery({ incident, report: response.id });
      history.retry();
    } catch (problem) {
      if (!pending.signal.aborted) fail(problem instanceof Error ? problem.message : 'Unable to start investigation');
    } finally {
      mark(false);
    }
  }
  const pending = busy || active?.state === 'queued' || active?.state === 'running';
  const visibleHistory = history.data ?? [];
  return <Page title="AI Investigator" description="Evidence-backed reports from archived incident data." action={active?.report && <button className="button" onClick={() => window.print()}><FileDown size={16}/>Print / Save PDF</button>}>
    <div className="investigator-toolbar panel">
      <label className="field">Correlated incident<select value={incident} onChange={(event) => { fail(''); setQuery({ incident: event.target.value }); }}>
        <option value="" disabled>{incidents.loading ? 'Loading incidents…' : 'Select an incident'}</option>
        {incident && !incidents.data?.some((row) => row.id === incident) && <option value={incident}>INC-{short(incident)}</option>}
        {incidents.data?.map((row) => <option key={row.id} value={row.id}>INC-{short(row.id)} · {row.leading_candidate ? serviceLabel(row.leading_candidate) : 'Unresolved'} · {row.recovery_status}</option>)}
      </select></label>
      <label className="field">Report version<select value={reportId ?? ''} onChange={(event) => setQuery({ incident, report: event.target.value })}>
        <option value="" disabled>No saved version</option>
        {reportId && !visibleHistory.some((row) => row.id === reportId) && <option value={reportId}>Selected report</option>}
        {visibleHistory.map((row) => <option key={row.id} value={row.id}>Version {row.version} · {active?.id === row.id ? active.state : row.state}</option>)}
      </select></label>
      <div className="actions"><button className="button primary" disabled={!incident || pending} onClick={() => void generate(false)}><Play size={15}/>Investigate</button>
        <button className="button" disabled={!incident || pending || !active} onClick={() => void generate(true)}><RefreshCw size={14}/>Regenerate</button></div>
    </div>
    {(error || incidents.error || run.error || history.error) && <Failure message={error || incidents.error || run.error || history.error || ''} retry={run.error ? run.retry : undefined}/>}
    <Panel title="Investigation workflow" description={provider.data ? `Configured provider · ${provider.data.mode}${provider.data.model ? ` · ${provider.data.model}` : ''}` : 'Provider information unavailable'}
      action={<Badge tone={active?.state === 'completed' ? 'good' : active?.state === 'failed' ? 'danger' : 'neutral'}>{active?.state ?? 'Ready'}</Badge>}>
      <Workflow run={active}/>
      {active?.error && <Failure message={active.error}/>}
    </Panel>
    {active?.report ? <ReadReport report={active.report} elapsed={active.elapsed_ms}/> : <Panel title="Investigation report"><Empty>{pending ? 'Waiting for the next persisted workflow update.' : 'Select a correlated incident and run an investigation.'}</Empty></Panel>}
  </Page>;
}
