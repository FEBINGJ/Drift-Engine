import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Download, FileText, Printer, ShieldAlert, ShieldCheck, Users as UsersIcon, Upload as UploadIcon } from "lucide-react";
import { useOrg } from "@/context.tsx";
import { api } from "@/lib/api.ts";
import { band, fmtDay, fmtDayShort, fmtInt, fmtTime, plural } from "@/lib/format.ts";
import type { Alert, Page, Upload, UserSummary } from "@/lib/types.ts";
import { Card, CardHeader, EmptyState, ErrorState, InfoNote, KpiCard, PageHeader, PageSkeleton, Segmented, Button, useLoad } from "@/components/ui.tsx";
import { RiskDonut, axisProps, chartColors } from "@/components/charts.tsx";

/** Read every page of a list the API serves in pieces of at most 200. */
async function readAll<T>(path: string, query: Record<string, string | number> = {}, cap = 5000): Promise<{ items: T[]; total: number }> {
  const items: T[] = [];
  let total = 0;
  while (items.length < cap) {
    const p = await api.get<Page<T>>(path, { ...query, limit: 200, offset: items.length });
    total = p.total;
    items.push(...p.items);
    if (p.items.length < 200 || items.length >= total) break;
  }
  return { items, total };
}

const PERIODS = [{ id: "7", label: "7 days" }, { id: "30", label: "30 days" }, { id: "90", label: "90 days" }, { id: "all", label: "All time" }];
const STATUS_COLOR: Record<string, string> = { open: chartColors.red, suspicious: chartColors.amber, locked: "#7c3aed", safe: chartColors.green };
const STATUS_NAME: Record<string, string> = { open: "Needs a decision", suspicious: "Suspicious", locked: "Lock requested", safe: "Safe" };

const csvCell = (v: unknown) => { const s = v == null ? "" : String(v); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };

function Tip({ active, payload, label }: { active?: boolean; payload?: { name: string; value: number; color: string }[]; label?: string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg">
      {label && <p className="mb-1 font-medium text-slate-700">{/^\d{4}-\d{2}-\d{2}$/.test(label) ? fmtDay(label) : label}</p>}
      {payload.map((p) => <p key={p.name} className="flex items-center gap-2 text-slate-600"><span className="h-2 w-2 rounded-full" style={{ background: p.color }} />{p.name}: <b className="text-slate-900">{fmtInt(p.value)}</b></p>)}
    </div>
  );
}

export function Reports() {
  const { overview: o } = useOrg();
  const [period, setPeriod] = useState("30");
  const data = useLoad(async () => {
    const [alerts, users, uploads] = await Promise.all([
      readAll<Alert>("/alerts"), readAll<UserSummary>("/users", { sort: "risk" }), api.get<Page<Upload>>("/uploads", { limit: 50 }),
    ]);
    return { alerts: alerts.items, users: users.items, uploads: uploads.items };
  }, [o?.last_score_run?.id]);

  const view = useMemo(() => {
    if (!data.data || !o) return null;
    const { alerts, users, uploads } = data.data;
    const newest = alerts.reduce((m, a) => (a.date > m ? a.date : m), "");
    const cutoff = period === "all" || !newest ? "" : (() => { const d = new Date(newest + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() - Number(period) + 1); return d.toISOString().slice(0, 10); })();
    const inPeriod = alerts.filter((a) => a.date >= cutoff);
    const perDay = new Map<string, number>();
    inPeriod.forEach((a) => perDay.set(a.date, (perDay.get(a.date) ?? 0) + 1));
    const days = [...perDay.entries()].sort(([a], [b]) => (a < b ? -1 : 1)).map(([date, n]) => ({ date, Alerts: n }));
    const status = ["open", "suspicious", "locked", "safe"].map((s) => ({ key: s, name: STATUS_NAME[s], value: inPeriod.filter((a) => a.status === s).length }));
    const decided = status.filter((s) => s.key !== "open").reduce((n, s) => n + s.value, 0);
    const dept = new Map<string, number>();
    inPeriod.forEach((a) => { const d = users.find((u) => u.user_id === a.user_id)?.department; if (d) dept.set(d, (dept.get(d) ?? 0) + 1); });
    const byDept = [...dept.entries()].sort(([, a], [, b]) => b - a).slice(0, 8).map(([name, n]) => ({ name, Alerts: n }));
    const bands = { calm: 0, watch: 0, high: 0 };
    users.forEach((u) => { if (u.max_risk_30d != null) bands[band(u.max_risk_30d, o.alert_threshold)]++; });
    const up = uploads.filter((u) => u.kind !== "users" && u.status !== "queued").slice(0, 8).reverse().map((u) => ({ name: `#${u.id}`, Saved: u.accepted, Refused: u.rejected, Repeats: u.duplicates }));
    return { inPeriod, days, status, decided, byDept, bands, up, cutoff, newest, users };
  }, [data.data, o, period]);

  if (!o) return <PageSkeleton />;
  if (data.error && !data.data) return <><PageHeader title="Reports" /><ErrorState message={data.error} onRetry={data.reload} /></>;
  if (!view) return <PageSkeleton />;
  const none = o.events_total === 0;

  function downloadCsv() {
    if (!view) return;
    const head = ["alert_id", "user_id", "day", "risk", "drift_risk", "model_risk", "signal", "status", "decided_by", "decided_at", "note"];
    const rows = view.inPeriod.map((a) => [a.id, a.user_id, a.date, a.risk, a.drift_risk, a.model_risk, a.signal, a.status, a.decided_by, a.decided_at, a.note].map(csvCell).join(","));
    const blob = new Blob([[head.join(","), ...rows].join("\n") + "\n"], { type: "text/csv" });
    const href = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = href; a.download = `alerts-${period === "all" ? "all" : `last-${period}-days`}.csv`; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
  }

  return (
    <>
      <PageHeader title="Reports" subtitle={`A summary of what Drift Mining found for ${o.name}. Everything here is read from your own data.`}
        actions={<div className="no-print flex gap-2"><Button variant="secondary" icon={Download} onClick={downloadCsv} disabled={view.inPeriod.length === 0}>Download CSV</Button><Button variant="secondary" icon={Printer} onClick={() => window.print()}>Print or save as PDF</Button></div>} />
      {none ? (
        <Card><EmptyState icon={FileText} title="Nothing to report yet" body="Reports fill in after the first upload has been scored." action={<a href="/data-sources/upload" className="text-sm font-medium text-teal-700 hover:underline">Upload activity</a>} /></Card>
      ) : (
        <>
          <div className="no-print mb-5 flex flex-wrap items-center justify-between gap-3">
            <Segmented options={PERIODS} value={period} onChange={setPeriod} />
            <p className="text-xs text-slate-500">{period === "all" ? "All alerts" : `Alerts from ${fmtDay(view.cutoff)} to ${fmtDay(view.newest)}`} · generated {fmtTime(new Date().toISOString())}</p>
          </div>
          <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
            <KpiCard icon={ShieldAlert} label="Alerts in this period" value={view.inPeriod.length} sub={`${view.status[0].value} still need a decision`} tone="red" />
            <KpiCard icon={ShieldCheck} label="Decided" value={view.inPeriod.length ? `${Math.round((view.decided / view.inPeriod.length) * 100)}%` : "none"} sub={`${view.decided} of ${view.inPeriod.length} alerts`} tone="green" />
            <KpiCard icon={UsersIcon} label="Users scored" value={fmtInt(o.users)} sub={`${view.bands.high} at or above your alert level`} tone="indigo" />
            <KpiCard icon={UploadIcon} label="Events saved" value={fmtInt(o.events_total)} sub={o.last_event_at ? `Latest ${fmtDay(o.last_event_at.slice(0, 10))}` : undefined} tone="teal" />
          </div>

          <div className="mb-6 grid gap-6 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader title="Alerts per day" subtitle={`Alert level ${o.alert_threshold}`} />
              <div className="h-64 px-3 pb-4 sm:px-5">
                {view.days.length === 0 ? <p className="py-20 text-center text-sm text-slate-500">No alerts in this period.</p> : (
                  <ResponsiveContainer><BarChart data={view.days} margin={{ top: 8, right: 8, bottom: 0, left: -24 }}>
                    <CartesianGrid vertical={false} stroke={chartColors.grid} />
                    <XAxis dataKey="date" tickFormatter={fmtDayShort} {...axisProps} minTickGap={24} />
                    <YAxis allowDecimals={false} {...axisProps} />
                    <Tooltip content={<Tip />} cursor={{ fill: "#f1f5f9" }} />
                    <Bar dataKey="Alerts" fill={chartColors.teal} radius={[3, 3, 0, 0]} isAnimationActive={false} />
                  </BarChart></ResponsiveContainer>
                )}
              </div>
            </Card>
            <Card>
              <CardHeader title="Alerts by decision" />
              <ul className="space-y-3 px-5 pb-5">
                {view.status.map((s) => (
                  <li key={s.key}>
                    <div className="flex justify-between text-sm"><span className="flex items-center gap-2 text-slate-700"><span className="h-2.5 w-2.5 rounded-full" style={{ background: STATUS_COLOR[s.key] }} />{s.name}</span><b className="tabular-nums text-slate-900">{s.value}</b></div>
                    <div className="mt-1 h-1.5 rounded-full bg-slate-100"><div className="h-full rounded-full" style={{ width: `${view.inPeriod.length ? (s.value / view.inPeriod.length) * 100 : 0}%`, background: STATUS_COLOR[s.key] }} /></div>
                  </li>
                ))}
              </ul>
            </Card>
          </div>

          <div className="mb-6 grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader title="Where users stand now" subtitle="Highest risk in the last 30 days, against your alert level." />
              <div className="px-5 pb-5"><RiskDonut calm={view.bands.calm} watch={view.bands.watch} high={view.bands.high} /></div>
            </Card>
            <Card>
              <CardHeader title="Alerts by department" subtitle={view.byDept.length ? undefined : "Needs a users file with departments."} />
              <div className="h-56 px-3 pb-4 sm:px-5">
                {view.byDept.length === 0 ? <p className="py-16 text-center text-sm text-slate-500">No department information yet. Upload a users file in Data sources.</p> : (
                  <ResponsiveContainer><BarChart data={view.byDept} layout="vertical" margin={{ top: 4, right: 12, bottom: 0, left: 8 }}>
                    <CartesianGrid horizontal={false} stroke={chartColors.grid} />
                    <XAxis type="number" allowDecimals={false} {...axisProps} />
                    <YAxis type="category" dataKey="name" width={96} {...axisProps} />
                    <Tooltip content={<Tip />} cursor={{ fill: "#f1f5f9" }} />
                    <Bar dataKey="Alerts" fill={chartColors.indigo} radius={[0, 3, 3, 0]} isAnimationActive={false} />
                  </BarChart></ResponsiveContainer>
                )}
              </div>
            </Card>
          </div>

          <Card className="mb-6">
            <CardHeader title="Recent uploads" subtitle="Rows saved, skipped as repeats, and refused." />
            <div className="h-56 px-3 pb-4 sm:px-5">
              {view.up.length === 0 ? <p className="py-16 text-center text-sm text-slate-500">No uploads yet.</p> : (
                <ResponsiveContainer><BarChart data={view.up} margin={{ top: 8, right: 8, bottom: 0, left: -12 }}>
                  <CartesianGrid vertical={false} stroke={chartColors.grid} />
                  <XAxis dataKey="name" {...axisProps} /><YAxis {...axisProps} />
                  <Tooltip content={<Tip />} cursor={{ fill: "#f1f5f9" }} />
                  <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="Saved" stackId="a" fill={chartColors.teal} isAnimationActive={false} />
                  <Bar dataKey="Repeats" stackId="a" fill={chartColors.grey} isAnimationActive={false} />
                  <Bar dataKey="Refused" stackId="a" fill={chartColors.amber} radius={[3, 3, 0, 0]} isAnimationActive={false} />
                </BarChart></ResponsiveContainer>
              )}
            </div>
          </Card>

          <InfoNote tone="slate" className="mb-2"><b>What this report does not show.</b> It counts alerts and decisions. It does not say how often the alerts were right: accuracy is measured offline on a labelled research dataset (CERT), and is reported separately, not here. {plural(view.users.length, "user")} are included.</InfoNote>
        </>
      )}
    </>
  );
}
