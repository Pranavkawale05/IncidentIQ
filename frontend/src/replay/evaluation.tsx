import { Badge, Page, Panel, format, methodLabel } from '../ui';
import { benchmark as b, benchmarkContext as context, docs } from './data';

const labels: Record<string, string> = {
  original_forest: 'Original Isolation Forest', selected_forest: 'Selected Isolation Forest',
  no_local_origin: 'Without local-origin attributes', no_timing: 'Without onset timing',
  no_dependencies: 'Without dependencies', no_logs: 'Without logs', no_traces: 'Without traces',
  no_metrics: 'Without metrics', robust_shift: 'Robust metric ranking',
  incidentiq_anomaly: 'IncidentIQ anomaly score', incidentiq_hybrid: 'IncidentIQ Hybrid',
  deterministic: 'Deterministic', ollama_assisted: 'Ollama-configured',
};
const label = (key: string) => labels[key] ?? methodLabel(key);
const pct = (rate: number) => `${(rate * 100).toFixed(1)}%`;
const count = (rate: number, total: number) => `${Math.round(rate * total)}/${total}`;

function Table({ headings, rows, name }: { headings: string[]; rows: (string | number)[][]; name: string }) {
  return <div className="table-scroll public-table" tabIndex={0} role="region" aria-label={name}><table>
    <thead><tr>{headings.map(h => <th key={h} scope="col">{h}</th>)}</tr></thead>
    <tbody>{rows.map(([name, ...cells]) => <tr key={name}><th scope="row">{name}</th>
      {cells.map((cell, i) => <td key={i}>{cell}</td>)}</tr>)}</tbody>
  </table></div>;
}

export default function Evaluation() {
  const splits = Object.values(b.detection.splits);
  const total = splits.reduce((sum, s) => sum + s.observations, 0);
  const runs = splits.reduce((sum, s) => sum + s.runs, 0);
  const { original_forest: original, selected_forest: selected } = b.detection.methods;
  const reduction = 1 - selected.false_positive_rate / original.false_positive_rate;
  const payload = 1 - context.history.compactBytes / context.history.fullBytes;
  const rca = Object.entries(b.rca.all_services);
  const rcaRows = (entries: typeof rca) => entries.map(([key, r]) => [
    label(key), count(r.top1, r.faults), count(r.top3, r.faults), r.mrr.toFixed(3), pct(r.abstention_rate),
    r.median_correct_top1_delay_seconds == null ? 'Unavailable' : `${r.median_correct_top1_delay_seconds.toFixed(2)} s`,
  ]);
  const rcaHeadings = ['Method', 'Top-1', 'Top-3', 'MRR', 'Abstained', 'Median correct localization'];
  return <>
    <Page title="ML Evaluation" description="Measured model, retrieval and investigation results with visible experimental scope."
      action={<Badge tone="violet">{b.version}</Badge>}/>
    <Panel title="Dataset and methodology" description={`${total} retained observations · ${runs} independent runs`}>
      <div className="panel-body stack">
        <p>Four healthy training runs cover steady, variable, burst and low traffic. Six validation runs select the model and calibration. Six later runs score the frozen policy on held-out faults and a healthy control.</p>
        <p>Feature history resets across runs. Missing observations, contaminated windows, warmup and transitions are excluded from the common confusion matrix. Fault metadata is used for scoring and stays outside inference.</p>
        <Table name="Chronological dataset splits" headings={['Split', 'Runs', 'Observations', 'Eligible healthy', 'Eligible fault', 'Missing', 'Warmup', 'Transitions']}
          rows={Object.entries(b.detection.splits).map(([k, s]) => [k, s.runs, s.observations, s.eligible_healthy, s.eligible_fault, s.missing, s.warmup, s.excluded_transition])}/>
      </div>
    </Panel>
    <Panel title="Anomaly detection comparison" description="Common held-out service-bucket evaluation">
      <div className="panel-body stack">
        <Table name="Detector performance" headings={['Detector', 'Precision', 'Recall', 'F1', 'False-positive rate', 'Fresh detections', 'Median delay']}
          rows={Object.entries(b.detection.methods).map(([k, r]) => [label(k), pct(r.precision), pct(r.recall), pct(r.f1),
            pct(r.false_positive_rate), `${r.detected_runs}/${r.fault_runs}`, r.median_detection_delay_seconds == null
              ? 'Unavailable' : `${format(r.median_detection_delay_seconds)} s`])}/>
        <Table name="Confusion matrices" headings={['Detector', 'True positive', 'False positive', 'True negative', 'False negative']}
          rows={Object.entries(b.detection.methods).map(([k, r]) => [label(k), r.confusion.tp, r.confusion.fp, r.confusion.tn, r.confusion.fn])}/>
        <p>The selected forest reduced false positives by about {format(reduction * 100, 0)}% relative to the original false-positive rate. Threshold remains the live default because it had higher bucket F1 and did not alert on the healthy control.</p>
      </div>
    </Panel>
    <Panel title="Root cause analysis" description="Ten controlled fault runs and two healthy controls on one checkout topology">
      <div className="panel-body stack"><Table name="Local rankings" headings={rcaHeadings}
        rows={rcaRows(rca.filter(([key]) => !key.startsWith('no_')))}/>
        <p>Hybrid uses local-origin span evidence and distinguishes an upstream symptom from the component that originated the failure.</p>
      </div>
    </Panel>
    <Panel title="RCA ablations" description="Ranking-stage replays over the original archived incident groupings">
      <div className="panel-body stack"><Table name="RCA feature ablations" headings={rcaHeadings}
        rows={rcaRows(rca.filter(([key]) => key === 'hybrid' || key.startsWith('no_')))}/>
        <p>Removing local-origin attributes weakens attribution. Removing traces produces complete abstention. The result depends on the instrumentation and this controlled topology.</p>
      </div>
    </Panel>
    <Panel title="External RCAEval subset" description={`RE1-OB metrics only · ${b.external.cases} cases · ${b.external.candidate_counts.join(', ')} candidate services · known fault onset`}>
      <div className="panel-body stack"><Table name="RE1-OB results" headings={['Method', 'Top-1', 'Top-3', 'MRR', 'Coverage', 'Abstention']}
        rows={Object.entries(b.external.methods).map(([k, r]) => [label(k), count(r.top1, b.external.cases), count(r.top3, b.external.cases),
          r.mrr.toFixed(3), pct(r.coverage), pct(r.abstention_rate)])}/>
        <p>Hybrid abstained on all cases because trace evidence was unavailable. This evaluation uses a pinned metrics-only subset and project adapters.</p>
      </div>
    </Panel>
    <Panel title="Runbook retrieval" description={`${b.retrieval.documents} evaluation documents · ${b.retrieval.questions} held-out authored queries`}>
      <div className="panel-body stack"><Table name="Retrieval rankings" headings={['Method', 'Recall@3', 'Precision@3', 'MRR@3', 'nDCG@3', 'Recall@5', 'p95 time']}
        rows={Object.entries(b.retrieval.methods).map(([k, r]) => [k === 'hybrid' ? 'Hybrid RRF' : label(k), pct(r.at_k['3'].recall),
          pct(r.at_k['3'].precision), r.at_k['3'].reciprocal_rank.toFixed(3), r.at_k['3'].ndcg.toFixed(3), pct(r.at_k['5'].recall), `${format(r.p95_ms, 3)} ms`])}/>
        <p>Semantic retrieval achieved the highest Recall@3. Hybrid fused lexical and semantic rankings and improved on BM25 in this corpus.</p>
      </div>
    </Panel>
    <Panel title="Agentic AI evaluation" description={`Paired measurement · ${b.investigation.model}`}>
      <div className="panel-body stack"><Table name="Investigation verification" headings={['Mode', 'Valid reports', 'Valid references', 'Verified numbers', 'Correct attribution', 'Required abstentions', 'Successful tools', 'Model completions', 'Median latency']}
        rows={Object.entries(b.investigation.modes).map(([k, r]) => [label(k), `${r.schema_valid}/${r.cases}`, `${r.valid_references}/${r.references}`,
          `${r.numeric_claims_grounded}/${r.numeric_claims_checked}`, `${r.correct_attributions}/${r.cases - r.expected_abstentions}`,
          `${r.correct_abstentions}/${r.expected_abstentions}`, `${r.tools_succeeded}/${r.tools}`, r.real_model_calls,
          r.median_ms >= 1000 ? `${format(r.median_ms / 1000)} s` : `${format(r.median_ms)} ms`])}/>
        <p>Verification checked structured outputs, archived references, numeric claims, labelled attributions and required abstentions for these cases. Llama 3 selected highlights from approved facts. One archive used deterministic reporting because it had no grounded facts.</p>
      </div>
    </Panel>
    <Panel title="Performance engineering" description="Recorded Apple Silicon lab measurements under steady simulated traffic">
      <div className="panel-body stack">
        <p>{pct(payload)} smaller report-history response in the tested batch. Preview p95 remained comparable.
          The container memory snapshot totalled {format(context.memoryMiB)} MiB across {context.containers} containers.</p>
        <Table name="Measured API latency" headings={['Probe', 'p50 (ms)', 'p95 (ms)', 'Largest response (bytes)']} rows={context.api}/>
        <p>Thirty sequential successful localhost reads per probe after five warmups, with an HTTP connection reused. Memory excludes Docker Desktop and Ollama.</p>
        <div className="actions"><a className="button" href={docs('FINAL_BENCHMARKS')}>Benchmark methodology and sources ↗</a></div>
      </div>
    </Panel>
  </>;
}
