import { Area, CartesianGrid, Cell, ComposedChart, Line, Pie, PieChart, ReferenceDot, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { RiskPoint } from "@/lib/types.ts";
import { fmtDayShort, fmtDay } from "@/lib/format.ts";

export const chartColors = { teal: "#0d9488", indigo: "#6366f1", red: "#ef4444", amber: "#f59e0b", green: "#10b981", blue: "#3b82f6", grey: "#94a3b8", grid: "#eef2f6", axis: "#94a3b8" };
export const axisProps = { tick: { fontSize: 11, fill: chartColors.axis }, axisLine: false, tickLine: false } as const;

export function ChartTooltip({ active, payload, label }: { active?: boolean; payload?: { name: string; value: number | null; color: string }[]; label?: string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg">
      {label && <p className="mb-1 font-medium text-slate-700">{fmtDay(label)}</p>}
      {payload.filter((p) => p.value != null).map((p) => (
        <p key={p.name} className="flex items-center gap-2 text-slate-600"><span className="h-2 w-2 rounded-full" style={{ background: p.color }} />{p.name}: <b className="text-slate-900">{Math.round(p.value as number)}</b></p>
      ))}
    </div>
  );
}

export function RiskDonut({ calm, watch, high, height = 190, label = "users" }: { calm: number; watch: number; high: number; height?: number; label?: string }) {
  const data = [{ name: "Normal", value: calm, color: chartColors.green }, { name: "Elevated", value: watch, color: chartColors.amber }, { name: "High", value: high, color: chartColors.red }];
  const total = calm + watch + high;
  return (
    <div className="flex flex-wrap items-center justify-center gap-6">
      <div className="relative shrink-0" style={{ width: height, height }}>
        <ResponsiveContainer>
          <PieChart>
            <Pie data={total ? data : [{ name: "none", value: 1, color: "#e2e8f0" }]} dataKey="value" nameKey="name" innerRadius="68%" outerRadius="100%" paddingAngle={total ? 2 : 0} stroke="none" startAngle={90} endAngle={-270} isAnimationActive={false}>
              {(total ? data : [{ color: "#e2e8f0" }]).map((d, i) => <Cell key={i} fill={d.color} />)}
            </Pie>
            {total > 0 && <Tooltip content={<ChartTooltip />} />}
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center"><span className="text-2xl font-semibold tabular-nums text-slate-900">{total.toLocaleString("en-US")}</span><span className="text-xs text-slate-500">{label}</span></div>
      </div>
      <ul className="min-w-40 space-y-2 text-sm">
        {data.map((d) => (
          <li key={d.name} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: d.color }} />
            <span className="flex-1 text-slate-600">{d.name}</span>
            <span className="font-medium tabular-nums text-slate-900">{d.value.toLocaleString("en-US")}</span>
            <span className="w-10 text-right text-xs tabular-nums text-slate-400">{total ? Math.round((d.value / total) * 100) : 0}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The risk of one person over time: the final risk, and which of the two scorers (drift, model) is behind it. */
export function RiskTrace({ points, threshold, height = 260, alertDays = [] }: { points: RiskPoint[]; threshold: number; height?: number; alertDays?: string[] }) {
  const data = points.map((p) => ({ date: p.date, risk: p.scored ? p.risk : null, drift: p.scored ? p.drift_risk : null, model: p.scored ? p.model_risk : null }));
  const hasModel = data.some((d) => d.model != null);
  if (data.filter((d) => d.risk != null).length < 2) return <p className="py-10 text-center text-sm text-slate-500">Not enough scored days yet to draw a trace.</p>;
  return (
    <div>
      <div style={{ height }}>
        <ResponsiveContainer>
          <ComposedChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -18 }}>
            <defs><linearGradient id="riskfill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={chartColors.teal} stopOpacity={0.22} /><stop offset="100%" stopColor={chartColors.teal} stopOpacity={0} /></linearGradient></defs>
            <CartesianGrid stroke={chartColors.grid} vertical={false} />
            <XAxis dataKey="date" {...axisProps} tickFormatter={fmtDayShort} minTickGap={36} />
            <YAxis domain={[0, 100]} ticks={[0, 25, 50, 75, 100]} {...axisProps} />
            <Tooltip content={<ChartTooltip />} />
            <ReferenceLine y={threshold} stroke={chartColors.red} strokeDasharray="5 5" label={{ value: `Alert level ${threshold}`, position: "insideTopRight", fontSize: 11, fill: chartColors.red }} />
            <Area type="monotone" dataKey="risk" name="Final risk" stroke={chartColors.teal} strokeWidth={2.5} fill="url(#riskfill)" connectNulls isAnimationActive={false} dot={false} />
            <Line type="monotone" dataKey="drift" name="Drift score" stroke={chartColors.indigo} strokeWidth={1.5} dot={false} connectNulls isAnimationActive={false} />
            {hasModel && <Line type="monotone" dataKey="model" name="Model score" stroke={chartColors.red} strokeWidth={1.5} strokeDasharray="2 3" dot={false} connectNulls isAnimationActive={false} />}
            {alertDays.map((d) => { const p = data.find((x) => x.date === d); return p && p.risk != null ? <ReferenceDot key={d} x={d} y={p.risk} r={5} fill={chartColors.red} stroke="#fff" strokeWidth={2} /> : null; })}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-500">
        <li className="flex items-center gap-1.5"><span className="h-0.5 w-5 rounded bg-teal-600" style={{ height: 3 }} />Final risk</li>
        <li className="flex items-center gap-1.5"><span className="h-0.5 w-5 bg-indigo-500" />Drift score</li>
        {hasModel && <li className="flex items-center gap-1.5"><span className="w-5 border-t-2 border-dotted border-red-500" />Model score</li>}
        {alertDays.length > 0 && <li className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-red-500" />Alert raised</li>}
      </ul>
    </div>
  );
}
