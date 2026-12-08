import { Link, useNavigate } from 'react-router-dom';
import { useReplay } from './components';

const stops = [
  ['System architecture', '/settings', 'Follow checkout requests through Gateway, Orders, Inventory and PostgreSQL.'],
  ['Healthy telemetry', '/monitoring', 'Select Healthy workload to see the pre-fault windows from the Inventory recording.'],
  ['Replay a fault', '/lab', 'Play or scrub the recording. The timeline follows the original observation times.'],
  ['Failure propagation', '/topology', 'Select a dependency to see which sampled calls carried errors or latency.'],
  ['Ranked cause', '/incidents', 'Open an archived incident and compare the affected service with the leading root cause candidate.'],
  ['Verified investigation', '/investigator', 'Open a citation to see the trace or metric observation that grounds the associated fact.'],
  ['Measured results', '/evaluation', 'Compare performance on held-out runs, ablations and the external metrics-only subset.'],
] as const;

export function Tour({ step, setStep }: { step: number; setStep: (value: number | null) => void }) {
  const [title, route, copy] = stops[step];
  const navigate = useNavigate();
  const { select } = useReplay();
  function go(index: number) {
    select('inventory_error');
    setStep(index);
    navigate(stops[index][1]);
  }
  return <section aria-label="Guided demo" className="public-tour">
    <div className="stack">
      <div className="tour-label"><span>Guided demo · Step {step + 1} of {stops.length}</span>
        <progress aria-label="Guided demo progress" value={step + 1} max={stops.length}/></div>
      <h2>{title}</h2><p>{copy}</p>
    </div>
    <div className="actions">
      <button className="button" onClick={() => go(step - 1)} disabled={step === 0}>Previous</button>
      <Link className="button" to={route} onClick={() => select('inventory_error')}>Open step</Link>
      {step < stops.length - 1 && <button className="button primary" onClick={() => go(step + 1)}>Next</button>}
      <button className="button" onClick={() => setStep(null)}>Exit tour</button>
    </div>
  </section>;
}
