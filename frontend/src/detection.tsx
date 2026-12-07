import { useEffect, useState } from 'react';

const methods = {
  threshold: 'Threshold',
  z_score: 'Rolling Z-score',
  ewma: 'EWMA',
  isolation_forest: 'Isolation Forest',
} as const;

type Method = keyof typeof methods;
type ScoreState = 'warmup' | 'insufficient_data' | 'model_unavailable' | 'normal' | 'anomalous';
type Score = { method: Method; state: ScoreState; score: number | null; threshold: number | null };
type Evidence = {
  timestamp: string;
  service: string;
  requests_per_second: number | null;
  error_ratio: number | null;
  p95_ms: number | null;
};
type Scored = { evidence: Evidence; scores: Score[] };
type Current = { sampled_at: string | null; stale: boolean; services: Scored[] };
type Readiness = {
  model_status: 'ready' | 'missing' | 'invalid';
  model: { version: string; train_samples: number } | null;
  primary: Method;
  step_seconds: number;
  last_collection_error: string | null;
};
type Incident = {
  id: string;
  service: string;
  status: 'active' | 'recovered';
  model: Method;
  severity: string;
  detected_at: string;
  recovered_at: string | null;
  score: number;
  evidence: Evidence;
};
type Evaluation = {
  dataset: string;
  methods: {
    method: Method;
    precision: number | null;
    recall: number | null;
    f1: number | null;
    false_positive_rate: number | null;
    runs_detected: number;
    fault_runs: number;
    median_detection_latency_seconds: number | null;
    inference_p95_ms: number;
  }[];
};

const states: Record<ScoreState, string> = {
  warmup: 'Warming up',
  insufficient_data: 'Missing data',
  model_unavailable: 'Model unavailable',
  normal: 'Normal',
  anomalous: 'Anomalous',
};

function timeOf(stamp: string | null) {
  return stamp ? new Date(stamp).toISOString().slice(11, 19) + ' UTC' : '—';
}

function percent(value: number | null) {
  return value === null ? '—' : `${(value * 100).toFixed(1)}%`;
}

export function usePolling<T>(path: string, interval = 5000) {
  const [state, setState] = useState<{ path: string; data?: T; error?: string }>({ path });
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    let request: AbortController;
    async function run() {
      request = new AbortController();
      const timeout = setTimeout(() => request.abort(), 4500);
      try {
        const response = await fetch(path, { signal: request.signal });
        if (!response.ok) {
          const error = await response.json().catch(() => ({}));
          throw new Error(typeof error.detail === 'string' ? error.detail : `HTTP ${response.status}`);
        }
        const data: T = await response.json();
        if (active) setState({ path, data });
      } catch (error) {
        if (active) {
          setState((previous) => ({
            path,
            data: previous.path === path ? previous.data : undefined,
            error: error instanceof Error && error.name === 'Error' ? error.message : 'Unable to reach detection API',
          }));
        }
      } finally {
        clearTimeout(timeout);
        if (active) timer = setTimeout(run, interval);
      }
    }
    void run();
    return () => {
      active = false;
      request.abort();
      clearTimeout(timer);
    };
  }, [path, interval]);
  return state.path === path ? state : { path };
}

function ScoreCell({ score }: { score: Score }) {
  return <>
    {score.score === null || score.threshold === null ? '—' :
      <span className="numeric">{score.score.toFixed(3)} / {score.threshold.toFixed(3)}</span>}
    <small className={score.state === 'anomalous' ? 'offline' : score.state === 'normal' ? 'up' : 'muted'}>
      {states[score.state]}
    </small>
  </>;
}

function History({ service, method, stepSeconds }: { service: string; method: Method; stepSeconds: number }) {
  const history = usePolling<Scored[]>(`/api/anomalies/history?service=${encodeURIComponent(service)}&limit=24`);
  const latest = history.data?.at(-1);
  const byTime = new Map(history.data?.map(({ evidence, scores }) =>
    [Date.parse(evidence.timestamp), scores.find((score) => score.method === method)]));
  const trend = latest ? Array.from({ length: 24 }, (_, index) => {
    const stamp = Date.parse(latest.evidence.timestamp) - (23 - index) * stepSeconds * 1000;
    return { stamp, score: byTime.get(stamp) };
  }) : [];
  return <div className="detection-history">
    {history.error && <p className="notice">{history.error}{latest && ' · last snapshot'}</p>}
    {latest ? <>
      <ol className="score-strip" aria-label={`${methods[method]} history for ${service}`}>
        {trend.map(({ stamp, score }) => {
          const label = `${timeOf(new Date(stamp).toISOString())} · ${score ? states[score.state] : 'Missing data'}`;
          return <li key={stamp} className={score?.state || 'insufficient_data'} title={label}>
            <span className="visually-hidden">{label}</span>
          </li>;
        })}
      </ol>
      <div className="metadata history-legend">
        <div className="history-keys">
          <span className="normal">Normal</span>
          <span className="anomalous">Anomalous</span>
          <span>Unavailable</span>
        </div>
        <span>Through {timeOf(latest.evidence.timestamp)}</span>
      </div>
    </> : !history.error && <p>{history.data ? 'Awaiting score history.' : 'Loading score history…'}</p>}
  </div>;
}

function Incidents() {
  const active = usePolling<Incident[]>('/api/incidents?status=active');
  const recovered = usePolling<Incident[]>('/api/incidents?status=recovered&limit=20');
  return <section className="detection-section" aria-labelledby="incident-title">
    <h2 id="incident-title">Incidents</h2>
    {([{ label: 'Active', response: active }, { label: 'Recovered', response: recovered }]).map(({ label, response }) =>
      <div key={label} className="incident-group">
        <h3>{label}</h3>
        {response.error && <p className="notice">{response.error}{response.data && ' · last snapshot'}</p>}
        {!response.data && !response.error && <p>Loading incidents…</p>}
        {response.data?.length === 0 && <p>No {label.toLowerCase()} incidents.</p>}
        {!!response.data?.length && <div className="table-wrap">
          <table aria-label={`${label} incidents`}>
            <thead><tr><th scope="col">Service</th><th scope="col">Detected</th><th scope="col">Recovered</th>
              <th scope="col">Detector</th><th scope="col">Detection evidence</th></tr></thead>
            <tbody>{response.data.map((incident) => <tr key={incident.id}>
              <th scope="row">{incident.service}<small className={label === 'Active' ? 'offline' : 'up'}>{incident.severity}</small></th>
              <td title={incident.detected_at}>{timeOf(incident.detected_at)}</td>
              <td title={incident.recovered_at ?? undefined}>{timeOf(incident.recovered_at)}</td>
              <td>{methods[incident.model]}<small className="muted">Score {incident.score.toFixed(3)}</small></td>
              <td>{percent(incident.evidence.error_ratio)} 5xx
                <small className="muted">{incident.evidence.p95_ms?.toFixed(1) ?? '—'} ms p95</small></td>
            </tr>)}</tbody>
          </table>
        </div>}
      </div>)}
  </section>;
}

function EvaluationPanel() {
  const { data, error } = usePolling<Evaluation>('/api/evaluations', 30000);
  return <section className="detection-section" aria-labelledby="evaluation-title">
    <h2 id="evaluation-title">Held-out comparison</h2>
    {error && <p className="notice">{error}{data && ' · last snapshot'}</p>}
    {!data && !error && <p>Loading evaluation…</p>}
    {data && <>
      <p>Simulated local demo · {data.dataset}</p>
      <div className="table-wrap"><table aria-label="Held-out detector comparison">
        <thead><tr><th scope="col">Detector</th><th scope="col">Precision</th><th scope="col">Recall</th>
          <th scope="col">F1</th><th scope="col">False positive rate</th><th scope="col">Runs detected</th>
          <th scope="col">Median delay</th><th scope="col">p95 scoring</th></tr></thead>
        <tbody>{data.methods.map((result) => <tr key={result.method}>
          <th scope="row">{methods[result.method]}</th>
          <td>{percent(result.precision)}</td><td>{percent(result.recall)}</td><td>{percent(result.f1)}</td>
          <td>{percent(result.false_positive_rate)}</td><td>{result.runs_detected} / {result.fault_runs}</td>
          <td>{result.median_detection_latency_seconds === null ? '—' : `${result.median_detection_latency_seconds.toFixed(1)} s`}</td>
          <td>{result.inference_p95_ms.toFixed(3)} ms</td>
        </tr>)}</tbody>
      </table></div>
    </>}
  </section>;
}

export function DetectionPanel() {
  const current = usePolling<Current>('/api/anomalies/current');
  const readiness = usePolling<Readiness>('/api/models');
  const services = current.data?.services || [];
  const [selected, setSelected] = useState('');
  const service = services.find((item) => item.evidence.service === selected)?.evidence.service
    ?? services[0]?.evidence.service;
  const model = readiness.data?.model;
  return <>
    <section className="detection-section" aria-labelledby="detection-title">
      <h2 id="detection-title">Live anomaly detection</h2>
      {readiness.error && <p className="notice">{readiness.error}</p>}
      {current.error && current.error !== readiness.error && <p className="notice">{current.error}</p>}
      {readiness.data && <p className="model-summary">
        {model ? `Isolation Forest ready · ${model.train_samples} training windows · ${model.version}`
          : `Isolation Forest artifact ${readiness.data.model_status}`}
        {' · '}Incident detector {methods[readiness.data.primary]}
      </p>}
      {readiness.data?.last_collection_error && <p className="notice">{readiness.data.last_collection_error}</p>}
      {!!services.length && <>
        <p className="footnote">Score / alert threshold · {timeOf(current.data?.sampled_at ?? null)}
          {(current.data?.stale || current.error) && ' · stale snapshot'}</p>
        <div className="table-wrap"><table aria-label="Live detector scores">
          <thead><tr><th scope="col">Service</th>{Object.values(methods).map((name) => <th scope="col" key={name}>{name}</th>)}</tr></thead>
          <tbody>{services.map((item) => <tr key={item.evidence.service}>
            <th scope="row">{item.evidence.service}</th>
            {item.scores.map((score) => <td key={score.method}><ScoreCell score={score} /></td>)}
          </tr>)}</tbody>
        </table></div>
        {service && readiness.data && <>
          <label className="service-select">Recent {methods[readiness.data.primary]} states
            <select value={service} onChange={(event) => setSelected(event.target.value)}>
              {services.map((item) => <option key={item.evidence.service}>{item.evidence.service}</option>)}
            </select>
          </label>
          <History service={service} method={readiness.data.primary} stepSeconds={readiness.data.step_seconds} />
        </>}
      </>}
      {!current.error && !services.length && <p>{current.data ? 'Waiting for the first aligned observations.' : 'Loading anomaly scores…'}</p>}
    </section>
    <Incidents />
    <EvaluationPanel />
  </>;
}
