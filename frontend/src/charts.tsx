import { useId, useLayoutEffect, useRef, useState } from 'react';
import type { Sample } from './api';
import { Empty, format, time } from './ui';

export const palette = ['#56dfc1', '#68aaff', '#b299fc', '#eebc75'];
export const metricLabels = {
  requests_per_second: ['Request rate', 'req/s'],
  p95_ms: ['P95 latency', 'ms'],
  error_ratio: ['HTTP 5xx rate', '%'],
} as const;
export type Series = { label: string; points: Sample[]; color: string; dashed?: boolean };
const x0 = 50;

export function aligned(points: Sample[], end: string, window: number, step: number, scale = 1): Sample[] {
  const stamp = Date.parse(end);
  const found = new Map(points.map((point) => [Date.parse(point.timestamp), point.value]));
  return Array.from({ length: Math.floor(window / step) + 1 }, (_, index) => {
    const ts = stamp - (window - index * step) * 1000;
    const value = found.get(ts);
    return { timestamp: new Date(ts).toISOString(), value: value == null ? null : value * scale };
  });
}

export function Chart({ series, unit, label, height = 240, showLegend = true }: {
  series: Series[]; unit: string; label: string; height?: number; showLegend?: boolean;
}) {
  const id = useId();
  const [hover, setHover] = useState<number | null>(null);
  const root = useRef<SVGSVGElement>(null);
  const [width, setWidth] = useState(720);
  const x1 = width - 15;
  const timestamps = [...new Set(series.flatMap((line) => line.points.map((point) => Date.parse(point.timestamp))))].sort((a, b) => a - b);
  const values = series.flatMap((line) => line.points.flatMap((point) => point.value == null ? [] : [point.value]));
  const drawable = values.length > 0 && timestamps.length > 0;
  useLayoutEffect(() => {
    const element = root.current;
    if (!element) return;
    const resize = () => setWidth(Math.max(240, Math.round(element.getBoundingClientRect().width)));
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    return () => observer.disconnect();
  }, [drawable]);
  if (!drawable) return <div className="chart-empty" style={{ minHeight: height }}><Empty>No samples for this view.</Empty></div>;
  const start = timestamps[0];
  const end = timestamps.at(-1)!;
  const timeTicks = start === end ? [0] : width < 465 ? [0, 0.5, 1] : [0, 0.25, 0.5, 0.75, 1];
  const low = Math.min(0, ...values);
  const peak = Math.max(0, ...values);
  const high = unit === '%' ? (peak === 0 ? 1 : Math.min(100, peak * 1.12)) : peak === 0 ? 1 : peak * 1.12;
  const top = 17;
  const bottom = height - 34;
  const x = (t: number) => x0 + (x1 - x0) * (t - start) / (end - start || 1);
  const y = (v: number) => bottom - (bottom - top) * (v - low) / (high - low);
  const dots = (line: Series) => line.points.reduce<Sample[][]>((groups, point) => {
    if (point.value == null) {
      if (groups.at(-1)?.length) groups.push([]);
    } else groups.at(-1)!.push(point);
    return groups;
  }, [[]]).filter((group) => group.length);
  const focused = hover == null ? null : timestamps[Math.min(hover, timestamps.length - 1)];
  return <div className="chart">
    <svg ref={root} viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" style={{ height }} role="img"
      tabIndex={0} aria-label={`${label} in ${unit}, from ${time(start)} to ${time(end)} UTC. Use arrow keys for values.`} aria-describedby={hover == null ? undefined : id}
      onMouseMove={(event) => {
        const rect = root.current!.getBoundingClientRect();
        const selected = start + (end - start) * ((event.clientX - rect.left) * width / rect.width - x0) / (x1 - x0);
        setHover(timestamps.reduce((best, t, i) => Math.abs(t - selected) < Math.abs(timestamps[best] - selected) ? i : best, 0));
      }} onMouseLeave={() => setHover(null)} onBlur={() => setHover(null)}
      onKeyDown={(event) => {
        if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
        event.preventDefault();
        setHover((previous) => Math.min(timestamps.length - 1, Math.max(0, (previous ?? timestamps.length - 1) + (event.key === 'ArrowLeft' ? -1 : 1))));
      }}>
      {[0, 1, 2, 3, 4].map((tick) => {
        const value = low + (high - low) * tick / 4;
        return <g key={tick}><line x1={x0} x2={x1} y1={y(value)} y2={y(value)} className="chart-grid"/>
          <text x={x0 - 10} y={y(value) + 4} textAnchor="end" className="chart-label">{format(value, high < 1 ? 2 : 1)}{unit === '%' ? '%' : ''}</text>
        </g>;
      })}
      {timeTicks.map((tick) => {
        const value = start + (end - start) * tick;
        return <text key={tick} x={x(value)} y={height - 11} textAnchor={tick === 0 ? 'start' : tick === 1 ? 'end' : 'middle'} className="chart-label">{time(value).slice(0, 8)}</text>;
      })}
      {series.map((line, i) => dots(line).map((group, j) => {
        const coords = group.map((point) => `${x(Date.parse(point.timestamp))},${y(point.value!)}`).join(' ');
        return <g key={`${line.label}-${j}`}>
          {i === 0 && !line.dashed && group.length > 1 && <polygon points={`${x(Date.parse(group[0].timestamp))},${bottom} ${coords} ${x(Date.parse(group.at(-1)!.timestamp))},${bottom}`} fill={line.color} opacity=".075"/>}
          {group.length > 1 ? <polyline points={coords} fill="none" stroke={line.color} strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeDasharray={line.dashed ? '5 5' : undefined}/>
            : <circle cx={x(Date.parse(group[0].timestamp))} cy={y(group[0].value!)} r="3" fill={line.color}/>}
        </g>;
      }))}
      {focused !== null && <line x1={x(focused)} x2={x(focused)} y1={top} y2={bottom} stroke="#76879d" strokeDasharray="4 4"/>}
    </svg>
    {focused !== null && <div className="chart-tooltip" id={id} role="status" style={{ left: `clamp(8px, ${x(focused) / width * 100}%, calc(100% - 155px))` }}>
      <strong>{time(focused)} UTC</strong>
      {series.map((line) => {
        const value = line.points.find((point) => Date.parse(point.timestamp) === focused)?.value;
        return <span key={line.label}><i style={{ background: line.color }}/>{line.label}<b>{value == null ? '—' : `${format(value)} ${unit}`}</b></span>;
      })}
    </div>}
    {showLegend && <div className="chart-legend">{series.map((line) => <span key={line.label}><i style={{ background: line.color }}/>{line.label}</span>)}<span className="chart-unit">{unit} · UTC</span></div>}
  </div>;
}
