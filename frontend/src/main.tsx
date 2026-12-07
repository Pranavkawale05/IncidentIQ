import { Activity, ArrowUpRight, BookOpen, Bot, FlaskConical, GitBranch, House, Menu, Settings2, ShieldAlert, X, ChartNoAxesCombined } from 'lucide-react';
import { StrictMode, Suspense, lazy, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, NavLink, Outlet, Route, Routes, useLocation } from 'react-router-dom';
import { type Metrics, type System, useResource } from './api';
import { Badge, Empty, Load, time } from './ui';
import { Monitoring, Overview } from './pages/telemetry';
import './style.css';

const Topology = lazy(() => import('./pages/topology').then((m) => ({ default: m.Topology })));
const Incidents = lazy(() => import('./pages/incidents').then((m) => ({ default: m.Incidents })));
const Investigator = lazy(() => import('./pages/investigator').then((m) => ({ default: m.Investigator })));
const Laboratory = lazy(() => import('./pages/lab').then((m) => ({ default: m.Laboratory })));
const Evaluation = lazy(() => import('./pages/evaluation').then((m) => ({ default: m.Evaluation })));
const Knowledge = lazy(() => import('./pages/knowledge').then((m) => ({ default: m.KnowledgeBase })));
const Settings = lazy(() => import('./pages/settings').then((m) => ({ default: m.Settings })));

const navigation = [
  { label: 'Observe', items: [{ to: '/', name: 'Overview', Icon: House }, { to: '/monitoring', name: 'Live Monitoring', Icon: Activity }, { to: '/topology', name: 'Service Topology', Icon: GitBranch }] },
  { label: 'Respond', items: [{ to: '/incidents', name: 'Incidents', Icon: ShieldAlert }, { to: '/investigator', name: 'AI Investigator', Icon: Bot }, { to: '/laboratory', name: 'Failure Laboratory', Icon: FlaskConical }] },
  { label: 'Workspace', items: [{ to: '/evaluation', name: 'ML Evaluation', Icon: ChartNoAxesCombined }, { to: '/knowledge', name: 'Knowledge Base', Icon: BookOpen }, { to: '/settings', name: 'Settings', Icon: Settings2 }] },
];

function Shell() {
  const location = useLocation();
  const [open, toggle] = useState(false);
  const menu = useRef<HTMLButtonElement>(null);
  const nav = useRef<HTMLElement>(null);
  const health = useResource<{status: string}>('/api/health', 8000);
  const system = useResource<System>('/api/system', location.pathname === '/laboratory' ? 2500 : 15000);
  const metrics = useResource<Metrics>('/api/metrics', 5000);
  const label = navigation.flatMap((group) => group.items).find((item) => item.to === location.pathname || (item.to !== '/' && location.pathname.startsWith(item.to + '/')))?.name ?? 'Not found';
  useEffect(() => { toggle(false); window.scrollTo(0, 0); document.title = label + ' · IncidentIQ'; }, [location.pathname, label]);
  useEffect(() => {
    if (!open) return;
    const frame = window.requestAnimationFrame(() => nav.current?.querySelector<HTMLElement>('a')?.focus());
    const close = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { toggle(false); menu.current?.focus(); }
    };
    window.addEventListener('keydown', close);
    return () => { window.cancelAnimationFrame(frame); window.removeEventListener('keydown', close); };
  }, [open]);
  return <div className="shell">
    <a className="skip" href="#content">Skip to content</a>
    {open && <button className="scrim" aria-label="Close navigation overlay" onClick={() => toggle(false)}/>}
    <aside ref={nav} className={'sidebar ' + (open ? 'opened' : '')} id="site-navigation">
      <Link to="/" className="brand"><img src="/incidentiq.svg" alt=""/><span>Incident<span>IQ</span><small>Infrastructure intelligence</small></span></Link>
      <nav aria-label="Main navigation">{navigation.map(({ label: section, items }) => <div className="nav-section" key={section}>
        <p>{section}</p>{items.map(({ to, name, Icon }) => <NavLink end={to === '/'} to={to} key={to} onClick={() => toggle(false)}><Icon size={18}/><span>{name}</span></NavLink>)}
      </div>)}</nav>
      <div className="sidebar-foot"><span className="workspace-icon"><Activity size={16}/></span><div><strong>Local workspace</strong><small>{system.error || system.data?.demo_enabled == null ? 'Environment status unavailable' : system.data.demo_enabled ? 'Demo mode enabled' : 'Demo mode disabled'}</small></div></div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <button ref={menu} className="icon-button mobile-menu" onClick={() => toggle((value) => !value)} aria-label={open ? 'Close navigation' : 'Open navigation'} aria-controls="site-navigation" aria-expanded={open}>{open ? <X size={21}/> : <Menu size={21}/>}</button>
        <div className="breadcrumb"><span>Workspace</span><span>/</span><strong>{label}</strong></div>
        <div className="header-status"><span className="refresh" title="Latest Prometheus sample">{metrics.error ? 'Last sample' : 'Updated'} {time(metrics.data?.sampled_at)} UTC</span>
          <Badge tone={health.error ? 'danger' : health.data?.status === 'ok' ? 'good' : 'neutral'}>{health.error ? 'Disconnected' : health.data?.status === 'ok' ? 'Connected' : 'Connecting'}</Badge>
          <a className="icon-button docs-link" title="API reference" aria-label="API reference" href="http://127.0.0.1:8000/docs"><ArrowUpRight size={18}/></a>
        </div>
      </header>
      <main id="content" tabIndex={-1}><Suspense fallback={<Load/>}><Outlet context={{ metrics, system }}/></Suspense></main>
    </div>
  </div>;
}
createRoot(document.getElementById('root')!).render(<StrictMode><BrowserRouter><Routes><Route element={<Shell/>}>
  <Route index element={<Overview/>}/><Route path="monitoring" element={<Monitoring/>}/><Route path="topology" element={<Topology/>}/>
  <Route path="incidents" element={<Incidents/>}/><Route path="incidents/:id" element={<Incidents/>}/><Route path="investigator" element={<Investigator/>}/>
  <Route path="laboratory" element={<Laboratory/>}/><Route path="evaluation" element={<Evaluation/>}/><Route path="knowledge" element={<Knowledge/>}/><Route path="settings" element={<Settings/>}/>
  <Route path="*" element={<Empty>Page not found. <Link to="/">Return to overview</Link>.</Empty>}/>
</Route></Routes></BrowserRouter></StrictMode>);
