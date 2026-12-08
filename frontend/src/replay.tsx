import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { HashRouter, Link, NavLink, Route, Routes, useLocation } from 'react-router-dom';
import { Activity, BookOpen, BrainCircuit, ChartNoAxesCombined, CircleDot, FlaskConical, Gauge, Menu, Network, Settings, X } from 'lucide-react';
import { Badge, Load } from './ui';
import { data, project } from './replay/data';
import { Overview, Monitoring, Lab } from './replay/telemetry';
import { Incidents, Investigator, Knowledge, System } from './replay/workspaces';
import { ReplayContext } from './replay/components';
import { Tour } from './replay/tour';
import './style.css';
import './replay.css';

const Topology = lazy(() => import('./replay/topology'));
const Evaluation = lazy(() => import('./replay/evaluation'));
const navigation = [
  ['/', 'Overview', Gauge, Overview], ['/monitoring', 'Monitoring', Activity, Monitoring],
  ['/topology', 'Service Topology', Network, Topology], ['/incidents', 'Incidents', CircleDot, Incidents],
  ['/investigator', 'AI Investigator', BrainCircuit, Investigator], ['/lab', 'Fault Laboratory', FlaskConical, Lab],
  ['/evaluation', 'ML Evaluation', ChartNoAxesCombined, Evaluation],
  ['/knowledge', 'Knowledge Base', BookOpen, Knowledge], ['/settings', 'Settings', Settings, System],
] as const;
const navGroups = [
  ['Operations', navigation.slice(0, 4)], ['Analysis', navigation.slice(4, 8)],
  ['Project', navigation.slice(8)],
] as const;

function Replay() {
  const [scenario, selectScenario] = useState(data.scenarios[2]);
  const [menu, setMenu] = useState(false);
  const [tour, setTour] = useState<number | null>(null);
  const location = useLocation();
  const main = useRef<HTMLElement>(null);
  const menuButton = useRef<HTMLButtonElement>(null);
  const firstRoute = useRef(true);
  const sidebar = useRef<HTMLElement>(null);
  const current = navigation.find(([path]) => path === location.pathname);
  const select = (id: string) => selectScenario(previous => data.scenarios.find(item => item.id === id) ?? previous);

  useEffect(() => {
    document.title = `${current?.[1] ?? 'Page unavailable'} · IncidentIQ Recorded Demo`;
    setMenu(false);
    if (firstRoute.current) firstRoute.current = false;
    else {
      window.scrollTo(0, 0);
      main.current?.focus();
    }
  }, [location.pathname, current]);

  useEffect(() => {
    if (menu) sidebar.current?.querySelector('nav a.active')?.scrollIntoView({ block: 'nearest' });
    if (menu) sidebar.current?.querySelector<HTMLElement>('nav a.active, nav a')?.focus();
  }, [menu]);

  return <ReplayContext.Provider value={{ scenario, select, startTour: () => setTour(0) }}>
    <div className="public-app" onKeyDown={event => {
      if (event.key === 'Escape' && menu) {
        setMenu(false);
        menuButton.current?.focus();
      }
    }}>
      <button className="skip" onClick={() => main.current?.focus()}>Skip to dashboard content</button>
      {menu && <button className="scrim" aria-label="Close navigation" onClick={() => { setMenu(false); menuButton.current?.focus(); }}/>}
      <aside ref={sidebar} id="public-navigation" className={`sidebar ${menu ? 'opened' : ''}`}>
        <Link to="/" className="brand" onClick={() => setMenu(false)}>
          <span className="public-mark"><Activity size={23} aria-hidden="true"/></span>
          <span>Incident<span>IQ</span><small>ROOT CAUSE INTELLIGENCE</small></span>
        </Link>
        <nav aria-label="Dashboard">
          {navGroups.map(([label, items]) =>
            <div className="nav-section" key={label}><p>{label}</p>
              {items.map(([path, title, Icon]) =>
                <NavLink key={path} to={path} end onClick={() => setMenu(false)}><Icon size={17} aria-hidden="true"/>{title}</NavLink>)}
            </div>)}
        </nav>
        <div className="sidebar-foot"><span className="workspace-icon"><FlaskConical size={15}/></span><div><strong>Checkout lab replay</strong><small>{data.benchmark}</small></div></div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <div className="breadcrumb">
            <button ref={menuButton} className="icon-button mobile-menu" aria-label={menu ? 'Close menu' : 'Open menu'} aria-controls="public-navigation"
              aria-expanded={menu} onClick={() => setMenu(!menu)}>{menu ? <X size={18}/> : <Menu size={18}/>}</button>
            <span className="public-crumb">Portfolio /</span><strong>{current?.[1] ?? 'Page unavailable'}</strong>
          </div>
          <a className="text-link public-source" href={project}>Source code ↗</a>
        </header>
        <div className="record-banner"><Badge tone="warning">RECORDED DEMO — NOT LIVE</Badge>
          <p>Evidence from controlled local checkout experiments.</p></div>
        {tour !== null && <Tour step={tour} setStep={setTour}/>}
        <main ref={main} tabIndex={-1} id="public-content">
          <Suspense fallback={<Load/>}>
            <Routes>{navigation.map(([path, , , Component]) => <Route key={path} path={path} element={<Component/>}/>)}
              <Route path="*" element={<><h1>Page unavailable</h1><Link to="/">Return to Overview</Link></>}/>
            </Routes>
          </Suspense>
        </main>
      </div>
    </div>
  </ReplayContext.Provider>;
}

createRoot(document.getElementById('root')!).render(<HashRouter><Replay/></HashRouter>);
