import { CartesianGrid, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { HistoryItem, Series } from '@/api/types';
import { fmtHours, fmtPatientTime } from '@/lib/format';
import { flagLabel } from '@/lib/risk';
import { TONE_STYLES } from './ui';

/** Colours of the seven vital signs and the line colour of a lab; the same colour for the same variable everywhere. */
export const VITAL_COLORS: Record<string, string> = {
  hr: '#ef4444',
  rr: '#8b5cf6',
  spo2: '#3b82f6',
  sbp: '#10b981',
  map: '#14b8a6',
  temp: '#f59e0b',
  gcs: '#64748b',
};
export const LAB_COLOR = '#2563eb';

/** Normal-ish bands drawn behind a vital sign (shading only, no clinical claim: adult resting ranges commonly quoted). */
export const REFERENCE_RANGE: Record<string, [number, number]> = {
  hr: [60, 100],
  rr: [12, 20],
  spo2: [94, 100],
  sbp: [100, 140],
  map: [70, 100],
  temp: [36.1, 37.8],
};

const tooltipProps = {
  contentStyle: { borderRadius: 10, border: '1px solid #e2e8f0', boxShadow: '0 12px 28px -12px rgba(15,23,42,.28)', fontSize: 12, padding: '8px 10px' },
  labelStyle: { fontWeight: 600, color: '#0f172a', marginBottom: 4 },
  itemStyle: { padding: 0 },
};
const axisTick = { fontSize: 11, fill: '#64748b' };

interface PointDatum {
  h: number;
  v: number;
  time: string;
}

export function toPoints(series: Series | undefined): PointDatum[] {
  return (series?.points ?? []).map((p) => ({ h: p.hours_since_icu_admit, v: p.value, time: p.time }));
}

/** Hour labels for the horizontal axis: whole hours on long spans, one decimal on short ones so the labels never repeat ("0h 0h 1h 1h"). */
function hourTick(domain: [number, number]) {
  const short = Math.abs(domain[1] - domain[0]) <= 8;
  return (h: number) => `${short ? Number(h.toFixed(1)) : Math.round(h)}h`;
}

/** One measured variable over the hours of the stay. `xDomain` keeps several charts on the same time span. */
export function SeriesChart({
  points,
  color,
  unit,
  label,
  decimals = 0,
  refRange,
  height = 150,
  xDomain,
}: {
  points: PointDatum[];
  color: string;
  unit: string;
  label: string;
  decimals?: number;
  refRange?: [number, number];
  height?: number;
  xDomain?: [number, number];
}) {
  const dots = points.length <= 16;
  const min = points.length ? Math.min(...points.map((p) => p.v)) : 0;
  const max = points.length ? Math.max(...points.map((p) => p.v)) : 1;
  const lo = refRange ? Math.min(min, refRange[0]) : min;
  const hi = refRange ? Math.max(max, refRange[1]) : max;
  const pad = Math.max((hi - lo) * 0.12, decimals ? 0.2 : 1);
  return (
    <div style={{ height }} className="w-full min-w-0">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={points} margin={{ top: 8, right: 12, bottom: 0, left: -10 }}>
          {refRange && <ReferenceArea y1={refRange[0]} y2={refRange[1]} fill="#10b981" fillOpacity={0.08} strokeOpacity={0} ifOverflow="hidden" />}
          <CartesianGrid stroke="#eef2f7" vertical={false} />
          <XAxis
            dataKey="h"
            type="number"
            domain={xDomain ?? ['dataMin', 'dataMax']}
            tickFormatter={hourTick(xDomain ?? [points[0]?.h ?? 0, points[points.length - 1]?.h ?? 1])}
            tick={axisTick}
            tickLine={false}
            axisLine={{ stroke: '#e2e8f0' }}
            allowDataOverflow
            minTickGap={16}
          />
          <YAxis
            domain={[Number((lo - pad).toFixed(2)), Number((hi + pad).toFixed(2))]}
            tick={axisTick}
            tickLine={false}
            axisLine={false}
            width={48}
            tickFormatter={(v: number) => (decimals ? v.toFixed(1) : String(Math.round(v)))}
            allowDataOverflow
          />
          <Tooltip
            labelFormatter={(_, payload) => {
              const p = payload?.[0]?.payload as PointDatum | undefined;
              return p ? `${fmtHours(p.h)} · ${fmtPatientTime(p.time)}` : '';
            }}
            formatter={(value) => [`${Number(value).toFixed(decimals)}${unit ? ` ${unit}` : ''}`, label]}
            {...tooltipProps}
          />
          <Line
            type="monotone"
            dataKey="v"
            name={label}
            stroke={color}
            strokeWidth={2}
            dot={dots ? { r: 3, strokeWidth: 0, fill: color } : false}
            activeDot={{ r: 4.5, strokeWidth: 2, stroke: '#fff' }}
            isAnimationActive={false}
            connectNulls
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

interface RiskDatum {
  h: number;
  risk: number;
  band: HistoryItem['band'];
  flag: HistoryItem['flag'];
  news2: number | null;
  time: string;
}

/** The risk of each stored prediction over the stay. Each dot has the colour of its band. Oldest on the left. */
export function RiskHistoryChart({ items, average, height = 240 }: { items: HistoryItem[]; average?: number | null; height?: number }) {
  const data: RiskDatum[] = [...items]
    .sort((a, b) => a.hours_since_icu_admit - b.hours_since_icu_admit)
    .map((i) => ({ h: i.hours_since_icu_admit, risk: i.risk_percent, band: i.band, flag: i.flag, news2: i.news2, time: i.made_at }));
  const top = Math.max(10, Math.ceil(Math.max(0, ...data.map((d) => d.risk), average ?? 0) * 1.15));
  return (
    <div style={{ height }} className="w-full min-w-0">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 10, right: 14, bottom: 0, left: -6 }}>
          {average != null && <ReferenceArea y1={Math.max(0, average - 0.05)} y2={average + 0.05} stroke="#64748b" strokeDasharray="4 4" strokeOpacity={0.6} ifOverflow="hidden" />}
          <CartesianGrid stroke="#eef2f7" vertical={false} />
          <XAxis dataKey="h" type="number" domain={['dataMin', 'dataMax']} tickFormatter={(h: number) => `${Math.round(h)}h`} tick={axisTick} tickLine={false} axisLine={{ stroke: '#e2e8f0' }} minTickGap={16} />
          <YAxis domain={[0, top]} tick={axisTick} tickLine={false} axisLine={false} width={48} tickFormatter={(v: number) => `${v}%`} allowDataOverflow />
          <Tooltip
            labelFormatter={(_, payload) => {
              const p = payload?.[0]?.payload as RiskDatum | undefined;
              return p ? `${fmtHours(p.h)} · ${fmtPatientTime(p.time)}` : '';
            }}
            formatter={(value, _name, item) => {
              const p = item.payload as RiskDatum;
              const tag = p.band ?? (p.flag ? flagLabel(p.flag) : '');
              return [`${Number(value).toFixed(1)}%${tag ? ` · ${tag}` : ''}${p.news2 != null ? ` · NEWS2 ${p.news2}` : ''}`, 'Risk'];
            }}
            {...tooltipProps}
          />
          <Line
            type="monotone"
            dataKey="risk"
            name="Risk"
            stroke="#475569"
            strokeWidth={2}
            isAnimationActive={false}
            dot={(props: { cx?: number; cy?: number; payload?: RiskDatum; index?: number }) => {
              const { cx, cy, payload, index } = props;
              if (cx == null || cy == null || !payload) return <g key={`d${index}`} />;
              const tone = payload.band ?? (payload.flag === 'Flagged' ? 'Flagged' : 'Clear');
              return <circle key={`d${index}`} cx={cx} cy={cy} r={3.5} fill={TONE_STYLES[tone].hex} stroke="#fff" strokeWidth={1.5} />;
            }}
            activeDot={{ r: 5, strokeWidth: 2, stroke: '#fff' }}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
