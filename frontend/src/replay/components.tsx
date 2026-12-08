import { createContext, useContext, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Badge, Empty, Panel, Time, serviceLabel } from '../ui';
import { data, scenarios, type Capture, type Scenario } from './data';

export const ReplayContext = createContext<{
  scenario: Scenario; select: (id: string) => void; startTour: () => void;
}>({ scenario: data.scenarios[2], select: () => {}, startTour: () => {} });
export const useReplay = () => useContext(ReplayContext);
export const scenarioName = (id: string) => scenarios[id as keyof typeof scenarios][0];

export function ScenarioSelect() {
  const { scenario, select } = useReplay();
  return <label className="field">Recorded scenario
    <select value={scenario.id} onChange={e => select(e.target.value)}>
      {data.scenarios.map(s => <option key={s.id} value={s.id}>{scenarioName(s.id)}</option>)}
    </select>
  </label>;
}

export function Destination({ to, children }: { to: string; children: ReactNode }) {
  return <Link to={to} className="button">{children}<span aria-hidden="true">↗</span></Link>;
}

export type Stage = 'All' | 'Healthy workload' | 'Fault window' | 'Recovery';
export const stageChoices = (capture: Capture): Stage[] =>
  capture.fault ? ['All', 'Healthy workload', 'Fault window', 'Recovery'] : ['All', 'Healthy workload'];
export function stageAt(capture: Capture, timestamp: number): Stage {
  if (!capture.fault || timestamp < Date.parse(capture.fault)) return 'Healthy workload';
  return timestamp < Date.parse(capture.reset!) ? 'Fault window' : 'Recovery';
}

export function Timeline({ capture }: { capture: Capture }) {
  return <ol className="record-timeline">
    <li><strong>Capture start</strong><Time value={capture.start}/></li>
    {capture.fault && <li><strong>Fault applied in lab</strong><Time value={capture.fault}/></li>}
    {capture.reset && <li><strong>Recovery observation begins</strong><Time value={capture.reset}/></li>}
    <li><strong>Capture ends</strong><Time value={capture.end}/></li>
  </ol>;
}

export function Ranking({ scenario, showTopologyLink = true }: { scenario: Scenario; showTopologyLink?: boolean }) {
  const archive = scenario.archive;
  const top = archive?.candidates[0];
  return <Panel title="Root cause intelligence" description={archive
    ? `${archive.id} · independent RCA capture` : `${scenario.rcaControl} · independent healthy RCA control`}>
    <div className="panel-body stack">{top ? <>
      <Badge tone={top.quality === 'strong' ? 'info' : 'warning'}>{top.quality} evidence</Badge>
      <h3>{serviceLabel(top.service)}</h3>
      <p>{archive!.traces} trace samples in the archive. Scores rank candidates and do not represent probabilities.</p>
      <ol className="record-ranking">{archive!.candidates.map(c =>
        <li key={c.service}>{serviceLabel(c.service)} <strong>{c.score.toFixed(3)}</strong></li>)}</ol>
    </> : <Empty>No ranked incident snapshot is available for this control.</Empty>}
      {showTopologyLink && <Destination to="/topology">Inspect dependencies</Destination>}
    </div>
  </Panel>;
}
