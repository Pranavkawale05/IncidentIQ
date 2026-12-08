import { AlertTriangle, ArrowUpRight, Check, ChevronRight, CircleHelp, Copy, Database, Inbox, RefreshCw, Server } from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type { Resource } from './api';

export const services = ['gateway', 'orders', 'inventory'] as const;
export const serviceLabel = (name: string) => ({ gateway: 'Gateway', orders: 'Orders', inventory: 'Inventory', postgres: 'PostgreSQL' }[name] ?? name);
export const methodLabel = (name: string) => ({ threshold: 'Threshold', z_score: 'Rolling Z-score', ewma: 'EWMA', isolation_forest: 'Isolation Forest', hybrid: 'Hybrid RCA', graph: 'PageRank', error_rate: 'Error rate', anomaly_score: 'Anomaly score', keyword: 'BM25 keyword', semantic: 'MiniLM + FAISS' }[name] ?? name.replaceAll('_', ' '));
export const format = (number: number | null | undefined, digits = 2) => number == null ? '—' : number.toLocaleString('en-US', { maximumFractionDigits: digits });
export const pct = (number: number | null | undefined) => number == null ? '—' : `${format(number * 100, 1)}%`;
export const short = (id: string) => id.slice(0, 8).toUpperCase();
export function time(value?: string | number | null) {
  return value != null ? new Date(value).toLocaleTimeString('en-GB', { timeZone: 'UTC' }) : '—';
}
export function stamp(value?: string | number | null) {
  return value != null ? `${new Date(value).toLocaleDateString('en-GB', { timeZone: 'UTC', day: 'numeric', month: 'short' })}, ${time(value)} UTC` : '—';
}
export function Time({ value }: { value?: string | number | null }) {
  return value == null ? <>—</> : <time dateTime={new Date(value).toISOString()} title={new Date(value).toLocaleString()}>{stamp(value)}</time>;
}
export function Badge({ children, tone = 'neutral', dot = true }: { children: ReactNode; tone?: string; dot?: boolean }) {
  return <span className={`badge ${tone}`}>{dot && <i />}{children}</span>;
}
export function Page({ title, description, action, children }: { title: string; description?: string; action?: ReactNode; children?: ReactNode }) {
  return <><section className="page-heading"><div><h1>{title}</h1>{description && <p>{description}</p>}</div>{action}</section>{children}</>;
}
export function Panel({ title, description, action, children, className = '' }: { title: string; description?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return <section className={`panel ${className}`}><header className="panel-header"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{action}</header>{children}</section>;
}
export function LinkButton({ to, children }: { to: string; children: ReactNode }) {
  return <Link className="button" to={to}>{children}<ArrowUpRight size={14}/></Link>;
}
export function TextLink({ to, children }: { to: string; children: ReactNode }) {
  return <Link className="text-link" to={to}>{children}<ChevronRight size={14}/></Link>;
}
export function Empty({ children = 'No records available.' }: { children?: ReactNode }) {
  return <div className="empty"><Inbox size={22} aria-hidden="true"/><p>{children}</p></div>;
}
export function Load() {
  return <div className="skeleton" role="status" aria-label="Loading data"><i/><i/><i/></div>;
}
export function Failure({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="notice error" role="status"><AlertTriangle size={16}/><span>{message}</span>{retry && <button className="button small" onClick={retry}><RefreshCw size={13}/>Retry</button>}</div>;
}
export function ResourceView<T>({ resource, children }: { resource: Resource<T> & { retry: () => void }; children: (data: T) => ReactNode }) {
  if (resource.loading) return <Load/>;
  return <>{resource.error && <Failure message={resource.data !== undefined ? `Last response retained. ${resource.error}` : resource.error} retry={resource.retry}/>}
    {resource.data !== undefined ? children(resource.data) : !resource.error && <Empty/>}</>;
}
export function ServiceName({ name }: { name: string }) {
  return <span className="service-name"><span className={`service-icon ${name}`}>{name === 'postgres' ? <Database size={14}/> : <Server size={14}/>}</span>{serviceLabel(name)}</span>;
}
export function CopyCode({ code }: { code: string }) {
  const [state, setState] = useState<'idle' | 'done' | 'error'>('idle');
  return <div className="copy-code"><pre>{code}</pre><button className="icon-button" aria-label={state === 'done' ? 'Copied' : 'Copy command'} title={state === 'error' ? 'Clipboard unavailable. Select the command to copy.' : 'Copy command'} onClick={() => {
    void navigator.clipboard.writeText(code).then(() => setState('done'), () => setState('error'));
  }}>{state === 'done' ? <Check size={16}/> : state === 'error' ? <CircleHelp size={16}/> : <Copy size={16}/>}</button></div>;
}
