import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import { DetectionPanel } from './detection';
import { RCAPanel } from './rca';

type Sample = { timestamp: string; value: number | null };
type Service = {
  service: string;
  scrape_up: boolean | null;
  requests_per_second: Sample[];
  error_ratio: Sample[];
  p95_ms: Sample[];
};
type Metrics = {
  source: 'prometheus';
  sampled_at: string;
  window_seconds: number;
  step_seconds: number;
  services: Service[];
};

const definitions = [
  { key: 'requests_per_second', title: 'Request rate', unit: ' req/s', factor: 1 },
  { key: 'p95_ms', title: 'p95 latency', unit: ' ms', factor: 1 },
  { key: 'error_ratio', title: '5xx rate', unit: '%', factor: 100 },
] as const;

function Metric({ samples, unit, factor, data }: {
  samples: Sample[]; unit: string; factor: number; data: Metrics;
}) {
  const end = Date.parse(data.sampled_at);
  const step = data.step_seconds * 1000;
  const values = new Map(samples.map((sample) => [Date.parse(sample.timestamp), sample.value]));
  const latest = values.get(end);
  const trend = Array.from({ length: 120 / data.step_seconds + 1 }, (_, i) =>
    values.get(end - 120_000 + i * step));
  const max = Math.max(...trend.map((value) => value ?? 0), 0);
  return <div className="metric">
    <p className="value">{latest == null ? '—' : `${(latest * factor).toFixed(2)}${unit}`}</p>
    <div className="trend" aria-hidden="true">
      {trend.map((value, i) => <i key={i} style={{
        height: value == null ? 0 : `${max > 0 ? Math.max(4, value / max * 100) : 4}%`,
      }} />)}
    </div>
  </div>;
}

function Dashboard() {
  const [data, setData] = useState<Metrics>();
  const [error, setError] = useState(false);

  useEffect(() => {
    let mounted = true;
    let timer: ReturnType<typeof setTimeout>;
    let request: AbortController;
    async function poll() {
      request = new AbortController();
      const timeout = setTimeout(() => request.abort(), 5000);
      try {
        const response = await fetch('/api/metrics', { signal: request.signal });
        if (!response.ok) throw new Error('Metrics unavailable');
        const metrics: Metrics = await response.json();
        if (mounted) {
          setData(metrics);
          setError(false);
        }
      } catch {
        if (mounted) setError(true);
      } finally {
        clearTimeout(timeout);
        if (mounted) timer = setTimeout(poll, 5000);
      }
    }
    void poll();
    return () => {
      mounted = false;
      request.abort();
      clearTimeout(timer);
    };
  }, []);

  const status = error ? (data ? 'Disconnected · last snapshot' : 'Disconnected')
    : data ? 'Connected' : 'Connecting';

  return <>
    <header>
      <div className="brand">Incident<span>IQ</span></div>
      <div className="environment">LOCAL DEMO</div>
    </header>
    <main>
      <section className="intro" aria-labelledby="page-title">
        <div>
          <h1 id="page-title">Live telemetry</h1>
          <p>Checkout traffic across gateway, orders and inventory.</p>
        </div>
        <div className={error ? 'connection offline' : 'connection'} role="status">{status}</div>
      </section>
      {error && <p className="notice" role="alert">Prometheus metrics are unavailable. Retrying automatically.</p>}
      {!error && !data && <p className="notice">Fetching metrics from Prometheus…</p>}
      {data && <>
        <div className="metadata">
          <span>Prometheus · {data.window_seconds}s rolling window · 2m history</span>
          <span>Snapshot {new Date(data.sampled_at).toISOString().slice(11, 19)} UTC</span>
        </div>
        <div className="table-wrap">
          <table aria-label="Service metrics">
            <thead><tr><th scope="col">Service</th>{definitions.map(({ title }) =>
              <th scope="col" key={title}>{title}</th>)}</tr></thead>
            <tbody>{data.services.map((service) => <tr key={service.service}>
              <th scope="row">
                {service.service}
                <small className={service.scrape_up ? 'up' : 'muted'}>
                  {service.scrape_up === null ? 'Awaiting scrape' : service.scrape_up ? 'Scrape up' : 'Scrape down'}
                </small>
              </th>
              {definitions.map(({ key, unit, factor }) => <td key={key}>
                <Metric samples={service[key]} unit={unit} factor={factor} data={data} />
              </td>)}
            </tr>)}</tbody>
          </table>
        </div>
        <p className="footnote">Each trend is scaled to its own range. A dash indicates a missing estimate.</p>
      </>}
      <DetectionPanel />
      <RCAPanel />
      <nav aria-label="Telemetry tools">
        <a href="http://127.0.0.1:9090">Prometheus ↗</a>
        <a href="http://127.0.0.1:16686">Jaeger ↗</a>
        <a href="/api/logs">Gateway logs ↗</a>
      </nav>
    </main>
  </>;
}

createRoot(document.getElementById('root')!).render(<StrictMode><Dashboard /></StrictMode>);
