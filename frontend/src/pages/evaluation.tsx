import { useState } from 'react';
import { useResource } from '../api';
import phase2 from '../data/phase2-seed42.json';
import phase3 from '../data/phase3-seed42.json';
import phase4 from '../data/phase4-authored-v1.json';
import phase6 from '../data/phase6-2026-12-07.json';
import { Badge, format, methodLabel, Page, Panel, pct, serviceLabel } from '../ui';

type Metric = Omit<(typeof phase2.methods)[number], 'precision' | 'recall' | 'f1' | 'false_positive_rate'> & { precision: number | null; recall: number | null; f1: number | null; false_positive_rate: number | null };
type Detection = Omit<typeof phase2, 'methods'> & { methods: Metric[] };
type Retrieval = { questions: number; recall_at_3: number; mrr_at_3: number };
type AiEval = Omit<typeof phase4, 'retrieval' | 'local_llm_comparison'> & {
  retrieval: Record<string, Retrieval | null>;
  local_llm_comparison?: { model: string; cases: { case: string; latency_ms: number; deterministic_ms: number; usage: { input_tokens: number | null; output_tokens: number | null } | null; mode?: string }[] };
};
function Matrix({ columns, rows }: { columns: string[]; rows: [string, (string | number)[]][] }) {
  return <div className="table-scroll"><table><thead><tr>{columns.map((heading) => <th key={heading} scope="col">{heading}</th>)}</tr></thead>
    <tbody>{rows.map(([label, cells]) => <tr key={label}><th scope="row">{label}</th>{cells.map((cell, index) => <td key={index}>{cell}</td>)}</tr>)}</tbody></table></div>;
}

function Phase6({ tab }: { tab: string }) {
  const detection = phase6.detection;
  const rca = phase6.rca;
  const labels: Record<string, string> = {
    original_forest: 'Original Isolation Forest', selected_forest: 'Selected Isolation Forest',
    no_local_origin: 'Without local-origin tags', no_timing: 'Without onset timing',
    no_dependencies: 'Without dependencies', no_logs: 'Without logs', no_traces: 'Without traces',
    no_metrics: 'Without metrics', mean_shift_z: 'Standardized mean shift', robust_shift: 'Robust median shift',
    incidentiq_anomaly: 'IncidentIQ anomaly score', incidentiq_hybrid: 'IncidentIQ Hybrid',
    deterministic: 'Deterministic', ollama_assisted: 'Ollama-configured pass',
  };
  const label = (key: string) => labels[key] ?? methodLabel(key);
  return <>
    {tab === 'Anomaly detection' && <>
      <Panel title="Held-out anomaly detection" description={detection.dataset}>
        <Matrix columns={['Method','Precision','Recall','F1','False positive rate','TP','FP','TN','FN','Fresh incidents','Delay p50','Inference p95']}
          rows={Object.entries(detection.methods).map(([key,r]) => [label(key), [
            pct(r.precision),pct(r.recall),pct(r.f1),pct(r.false_positive_rate),
            r.confusion.tp,r.confusion.fp,r.confusion.tn,r.confusion.fn,`${r.detected_runs}/${r.fault_runs}`,
            r.median_detection_delay_seconds == null ? '—' : `${format(r.median_detection_delay_seconds)} s`,
            `${format(r.inference_p95_ms,4)} ms`,
          ]])}/>
        <p className="inline-note">The live threshold scored higher bucket F1. The selected forest opened more fresh incidents and alerted on the healthy control.</p>
      </Panel>
      <Panel title="Dataset composition" description="Independent local runs with chronological splits">
        <Matrix columns={['Split','Runs','Observations','Healthy','Fault','Warmup','Missing','Transitions']}
          rows={Object.entries(detection.splits).map(([key,r]) => [key, [
            r.runs,r.observations,r.eligible_healthy,r.eligible_fault,r.warmup,r.missing,r.excluded_transition,
          ]])}/>
      </Panel>
    </>}
    {tab === 'Root cause analysis' && <>
      <Panel title="Local RCA and ablations" description="Ten held-out faults and two healthy controls">
        <Matrix columns={['Method','Top-1','Top-3','MRR','Coverage','Attribution errors','Abstention','Median delay','HTTP-only Top-1']}
          rows={Object.entries(rca.all_services).map(([key,r]) => [label(key), [
            pct(r.top1),pct(r.top3),format(r.mrr,3),pct(r.coverage),r.attribution_errors,pct(r.abstention_rate),
            r.median_correct_top1_delay_seconds == null ? '—' : `${format(r.median_correct_top1_delay_seconds)} s`,
            pct(rca.http_only[key as keyof typeof rca.http_only].top1),
          ]])}/>
        <p className="inline-note">Metric methods lack PostgreSQL coverage. Hybrid accuracy dropped when lab local-origin attributes were removed.</p>
      </Panel>
      <Panel title="RCAEval metrics subset" description={`Online Boutique RE1 v2 · ${phase6.external.cases} cases · oracle onset`}>
        <Matrix columns={['Method','Top-1','Top-3','MRR','Coverage','Abstention']}
          rows={Object.entries(phase6.external.methods).map(([key,r]) => [label(key), [
            pct(r.top1),pct(r.top3),format(r.mrr,3),pct(r.coverage),pct(r.abstention_rate),
          ]])}/>
        <p className="inline-note">This subset provides metrics only. Hybrid abstained because it had no trace evidence.</p>
      </Panel>
    </>}
    {tab === 'Retrieval' && <Panel title="Held-out runbook retrieval" description={`${phase6.retrieval.documents} documents · ${phase6.retrieval.questions} labelled queries`}>
      <Matrix columns={['Method','Recall@3','Precision@3','MRR@3','nDCG@3','Recall@5','p95 latency','No-answer queries with hits']}
        rows={Object.entries(phase6.retrieval.methods).map(([key,r]) => [key === 'hybrid' ? 'Hybrid RRF' : label(key), [
          pct(r.at_k['3'].recall),pct(r.at_k['3'].precision),format(r.at_k['3'].reciprocal_rank,3),format(r.at_k['3'].ndcg,3),
          pct(r.at_k['5'].recall),`${format(r.p95_ms,3)} ms`,`${r.no_answer_questions_with_hits}/${r.no_answer_questions}`,
        ]])}/>
      <p className="inline-note">Hybrid improved on BM25. Semantic retrieval led at cutoff 3. Grades were authored and fixed before scoring.</p>
    </Panel>}
    {tab === 'Investigation' && <Panel title="Paired local investigator comparison" description={`Nine archived or modified cases · ${phase6.investigation.model}`}>
      <Matrix columns={['Mode','Valid reports','Valid references','Grounded numbers','Correct abstentions','Unsupported attribution','Tool success','Median time','Real model calls','Input tokens','Output tokens']}
        rows={Object.entries(phase6.investigation.modes).map(([key,r]) => [label(key), [
          `${r.schema_valid}/${r.cases}`,`${r.valid_references}/${r.references}`,`${r.numeric_claims_grounded}/${r.numeric_claims_checked}`,
          `${r.correct_abstentions}/${r.expected_abstentions}`,r.unsupported_attributions,`${r.tools_succeeded}/${r.tools}`,
          `${format(r.median_ms)} ms`,r.real_model_calls,r.real_model_calls ? r.input_tokens : '—',r.real_model_calls ? r.output_tokens : '—',
        ]])}/>
      <p className="inline-note">Ollama selected highlights from verified facts. One archive had no grounded facts and used deterministic reporting.</p>
    </Panel>}
    <p className="inline-note">Recorded measurements from a small local lab, authored queries and a metrics-only external subset. Results are versioned separately from live telemetry.</p>
  </>;
}

export function Evaluation() {
  const detection = useResource<Detection>('/api/evaluations');
  const ai = useResource<{ available: boolean; results: AiEval | null }>('/api/ai/evaluation');
  const [tab, select] = useState('Anomaly detection');
  const [snapshot, setSnapshot] = useState('phase6');
  const detector = detection.data ?? phase2;
  const rag = ai.data?.results ?? phase4;
  const d = rag.investigation;
  const comparison = ai.data?.results?.local_llm_comparison ?? phase4.local_llm_comparison;
  return <Page title="ML & AI evaluation" description="Measured results from local experiments and labelled fixtures." action={<label className="field">Benchmark version
    <select value={snapshot} onChange={(event) => setSnapshot(event.target.value)}>
      <option value="phase6">{phase6.version}</option><option value="legacy">Phases 2–4 snapshots</option>
    </select>
  </label>}>
    <div className="tabs standalone" aria-label="Evaluation sections">{['Anomaly detection','Root cause analysis','Retrieval','Investigation'].map((label) =>
      <button key={label} aria-pressed={tab === label} onClick={() => select(label)}>{label}</button>)}</div>
    {snapshot === 'phase6' ? <Phase6 tab={tab}/> : <>
    {tab === 'Anomaly detection' && <>
      <Panel title="Anomaly detection" description={detector.dataset} action={<Badge>{detection.data && !detection.error ? 'Local API artifact' : 'Phase 2 seed 42 snapshot'}</Badge>}>
        <Matrix columns={['Detector','Precision','Recall','F1','False positive rate','TP','FP','TN','FN','Runs detected']} rows={detector.methods.map((r) => [methodLabel(r.method), [pct(r.precision), pct(r.recall), pct(r.f1), pct(r.false_positive_rate), r.true_positive,r.false_positive,r.true_negative,r.false_negative,r.runs_detected+'/'+r.fault_runs]])}/>
      </Panel>
      <Panel title="Dataset composition" description="Timestamped service windows from the owned lab.">
        <Matrix columns={['Split','Runs','Observations','Eligible healthy','Eligible fault']} rows={Object.entries(detector.splits).map(([key,r]) => [key,[r.runs,r.observations,r.eligible_healthy,r.eligible_fault]])}/>
        <p className="inline-note">Small local dataset. Missing windows, warmup and transitions are excluded from eligible counts.</p>
      </Panel>
    </>}
    {tab === 'Root cause analysis' && <>
      <Panel title="Root cause ranking" description="Five held-out local faults · Phase 3 seed 42" action={<Badge>Verified snapshot</Badge>}>
        <Matrix columns={['Method','Top-1','Top-3','MRR','Coverage','Wrong attribution','Insufficient evidence','Median correct delay']} rows={Object.entries(phase3.methods).map(([key,r]) =>
          [methodLabel(key),[pct(r.top1),pct(r.top3),format(r.mrr,3),pct(r.coverage),pct(r.incorrect_attribution_rate),pct(r.insufficient_evidence_rate),r.median_correct_top1_latency_seconds == null ? '—' : format(r.median_correct_top1_latency_seconds)+' s']])}/>
      </Panel>
      <Panel title="Held-out scenarios" description="First candidate returned by each method">
        <Matrix columns={['Scenario','Expected',...Object.keys(phase3.methods).map(methodLabel)]} rows={phase3.methods.hybrid.cases.map((r) =>
          [r.scenario.replaceAll('_',' '),[serviceLabel(r.expected),...Object.values(phase3.methods).map((m) => {
            const top = m.cases.find((entry) => entry.scenario === r.scenario)?.candidates[0]; return top ? serviceLabel(top) : 'Abstained';
          })]])}/>
        <p className="inline-note">One held-out trial per fault type. Top-3 has limited resolution with at most four candidates.</p>
      </Panel>
    </>}
    {tab === 'Retrieval' && <Panel title="Runbook retrieval" description="10 authored documents · 12 labelled questions" action={<Badge>{ai.data?.results && !ai.error ? 'Local API artifact' : 'Phase 4 authored-v1 snapshot'}</Badge>}>
      <Matrix columns={['Method','Queries','Recall@3','MRR@3']} rows={Object.entries(rag.retrieval).map(([key,r]) => [key === 'semantic' ? 'MiniLM + FAISS' : key === 'hybrid' ? 'Hybrid RRF' : 'BM25 keyword',[r?.questions ?? '—',format(r?.recall_at_3,3),format(r?.mrr_at_3,3)]])}/>
      <p className="inline-note break">{rag.embedding ?? 'No semantic measurement for this artifact.'}</p>
    </Panel>}
    {tab === 'Investigation' && <>
      <Panel title="Evidence validation" description="Phase 4 authored fixtures"><div className="panel-body"><dl className="metric-list">{[
        ['Valid citations', d.valid_citations+'/'+d.citations],
        ['Valid reports', d.valid_report_schemas+'/'+d.cases.length],
        ['Correct abstentions',d.correct_abstentions+'/'+d.expected_abstentions],
        ['Successful tool calls',d.tools_succeeded+'/'+d.tool_calls],
        ['Invalid drafts rejected',Object.values(d.invalid_drafts_rejected).filter(Boolean).length+'/'+Object.keys(d.invalid_drafts_rejected).length],
        ['Deterministic median',format(d.median_ms)+' ms'],
      ].map(([label,value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl></div></Panel>
      <Panel title="Measured local LLM comparison" description={comparison.model} action={<Badge>Offline experiment</Badge>}>
        <Matrix columns={['Case','Deterministic','Model-assisted','Input tokens','Output tokens']} rows={comparison.cases.map((r) =>
          [r.case,[format(r.deterministic_ms)+' ms',format(r.latency_ms)+' ms',format(r.usage?.input_tokens,0),format(r.usage?.output_tokens,0)]])}/>
        <p className="inline-note">The local model selects highlights from validated facts. The two measured cases do not estimate production accuracy.</p>
      </Panel>
    </>}
    </>}
  </Page>;
}
