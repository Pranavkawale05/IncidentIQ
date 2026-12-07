import { useEffect, useState } from 'react';
import { usePolling } from './detection';

type Fact = { id: string; text: string; references: string[] };
type Report = {
  execution_mode: string; model: string | null; provider_note: string | null;
  summary: Fact[]; timeline: Fact[];
  probable_cause: string | null; evidence_quality: string;
  propagation: string[][]; propagation_evidence?: Fact[]; supporting: string[]; contradictory: string[];
  history: { id: string; probable_cause: string | null; recovered_at: string }[];
  retrieval: { mode: string; fallback: string | null; hits: { document: { id: string; title: string; source: string; version: string }; excerpt: string }[] };
  recommendations: { document_id: string; action: string; recovery_check: string }[];
  citations: { id: string; detail: string; trace_id: string | null }[];
  missing: string[]; limitations: string[];
};
type Run = {
  id: string; version: number; state: string; steps: string[];
  elapsed_ms: number | null; error: string | null; report: Report | null;
};

function SavedReport({ report }: { report: Report }) {
  return <>
    <p>{report.execution_mode === 'deterministic' ? 'Deterministic evidence report' : `Model-assisted · ${report.model}`}.
      {' '}{report.probable_cause ? `Probable cause: ${report.probable_cause} · ${report.evidence_quality} evidence`
        : 'Insufficient evidence for a probable cause.'}</p>
    {report.provider_note && <p className="notice">{report.provider_note}</p>}
    <h4>Executive summary</h4>
    {report.summary.length ? <ul>{report.summary.map((fact) =>
      <li key={fact.id}>{fact.text} <small>{fact.references.join(' · ')}</small></li>)}</ul>
      : <p>No summary claims passed the evidence gate.</p>}
    {report.propagation_evidence?.length
      ? report.propagation_evidence.map((path) => <p key={path.id}>{path.text} <small>{path.references.join(' · ')}</small></p>)
      : report.propagation.map((path) => <p key={path.join('>')}>{path.join(' → ')}</p>)}
    <details><summary>Evidence and timeline</summary>
      <ul>{report.timeline.map((item) => <li key={item.id}>{item.text} <small>{item.references.join(' · ')}</small></li>)}</ul>
      <p>Supporting {report.supporting.join(' · ') || 'none captured'}</p>
      <p>Contradictory {report.contradictory.join(' · ') || 'none captured'}</p>
      <ul>{report.citations.map((item) => <li key={item.id}>
        <strong>{item.id}</strong> · {item.detail}
        {item.trace_id && <> · <a href={`http://127.0.0.1:16686/trace/${item.trace_id}`}>Jaeger trace</a></>}
      </li>)}</ul>
    </details>
    <details><summary>Retrieved runbooks · {report.retrieval.mode}</summary>
      {report.retrieval.fallback && <p>{report.retrieval.fallback}</p>}
      <ul>{report.retrieval.hits.map(({ document, excerpt }) => <li key={document.id}>
        <strong>{document.title}</strong> · {document.id} v{document.version}
        <small>{document.source}</small><p>{excerpt}</p>
      </li>)}</ul>
    </details>
    <details><summary>Remediation and recovery checks · manual review</summary>
      <ul>{report.recommendations.map((item) => <li key={item.document_id}>
        {item.action}<p>{item.recovery_check}</p><small>{item.document_id}</small>
      </li>)}</ul>
    </details>
    <details><summary>Similar reviewed investigations</summary>
      {report.history.length ? <ul>{report.history.map((item) => <li key={item.id}>
        <a href={`/api/rca/incidents/${item.id}`}>{item.id}</a> · {item.probable_cause || 'cause unresolved'}
        <small>{item.recovered_at}</small>
      </li>)}</ul> : <p>No matching reviewed case.</p>}
    </details>
    {[...report.missing, ...report.limitations].map((note) => <p key={note} className="footnote">{note}</p>)}
  </>;
}

export function AiInvestigator({ incidentId }: { incidentId: string }) {
  const history = usePolling<Run[]>(`/api/ai/reports?incident_id=${incidentId}&limit=8`, 5000);
  const [chosen, select] = useState<Run | null>(null);
  const [error, showError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const active = chosen ?? history.data?.[0];
  const runId = active?.id;
  const running = active && (active.state === 'queued' || active.state === 'running');

  useEffect(() => {
    if (!runId || !running) return;
    const controller = new AbortController();
    const timer = setInterval(async () => {
      try {
        const response = await fetch(`/api/ai/reports/${runId}`, { signal: controller.signal });
        if (!response.ok) throw new Error('Report status unavailable');
        const status: Run = await response.json();
        if (!controller.signal.aborted) select(status);
      } catch {
        if (!controller.signal.aborted) showError('Report status unavailable. Retrying…');
      }
    }, 1000);
    return () => { controller.abort(); clearInterval(timer); };
  }, [runId, running]);

  async function submit(regenerate: boolean) {
    showError('');
    setSubmitting(true);
    try {
      const response = await fetch(`/api/ai/incidents/${incidentId}/reports`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ regenerate }),
      });
      if (!response.ok) throw new Error('Could not start the investigation');
      select(await response.json());
    } catch (problem) {
      showError(problem instanceof Error ? problem.message : 'Investigator unavailable');
    } finally {
      setSubmitting(false);
    }
  }
  return <section className="investigator-panel">
    <h3>AI Investigator</h3>
    <div className="rca-actions">
      <button type="button" disabled={submitting || Boolean(running)} onClick={() => void submit(false)}>Investigate</button>
      {active && <button type="button" disabled={submitting || Boolean(running)} onClick={() => void submit(true)}>Regenerate</button>}
    </div>
    {(error || history.error) && <p className="notice">{error || history.error}</p>}
    {!!history.data?.length && <label className="service-select">Report history
      <select value={history.data.some((entry) => entry.id === runId) ? runId : ''}
        onChange={(event) => select(history.data?.find((entry) => entry.id === event.target.value) ?? null)}>
        {active && !history.data.some((entry) => entry.id === runId) && <option value="">New report</option>}
        {history.data.map((item) => <option key={item.id} value={item.id}>Version {item.version} · {item.state}</option>)}
      </select>
    </label>}
    {active && <>
      <p role="status">Version {active.version} · {active.state}{active.elapsed_ms === null ? '' : ` · ${active.elapsed_ms.toFixed(1)} ms`}</p>
      {!!active.steps.length && <p className="footnote">Completed steps · {active.steps.map((step) => step.replaceAll('_', ' ')).join(' → ')}</p>}
      {active.error && <p className="notice">{active.error}</p>}
      {active.report && <SavedReport report={active.report} />}
    </>}
  </section>;
}
