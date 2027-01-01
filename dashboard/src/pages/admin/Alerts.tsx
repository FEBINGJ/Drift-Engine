import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { CheckCircle2, Clock, Search, ShieldAlert, ShieldCheck, X } from "lucide-react";
import { useOrg } from "@/context.tsx";
import { api } from "@/lib/api.ts";
import { fmtDay } from "@/lib/format.ts";
import type { Alert, Page } from "@/lib/types.ts";
import { Card, EmptyState, ErrorState, Input, KpiCard, PageHeader, Pagination, PageSkeleton, RiskScore, Segmented, StatusBadge, TableWrap, td, th, useDebounced, useLoad } from "@/components/ui.tsx";
import { Parts, TopReason } from "@/components/bits.tsx";
import { useEffect, useState } from "react";

const SIZE = 25;
const TABS = [{ id: "open", label: "Needs a decision" }, { id: "suspicious", label: "Suspicious" }, { id: "locked", label: "Lock requested" }, { id: "safe", label: "Safe" }, { id: "all", label: "All" }];

export function AlertsPage() {
  const { overview: o } = useOrg();
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const status = sp.get("status") ?? "open";
  const page = Math.max(1, Number(sp.get("page") ?? 1) || 1);
  const [user, setUser] = useState(sp.get("user") ?? "");
  const duser = useDebounced(user.trim(), 300);

  const set = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(sp);
    for (const [k, v] of Object.entries(patch)) { if (v) next.set(k, v); else next.delete(k); }
    setSp(next, { replace: true });
  };
  useEffect(() => { if ((sp.get("user") ?? "") !== duser) set({ user: duser || null, page: null }); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [duser]);

  const list = useLoad(() => api.get<Page<Alert>>("/alerts", { status: status === "all" ? "" : status, user_id: duser, limit: SIZE, offset: (page - 1) * SIZE }), [status, duser, page, o?.open_alerts]);
  if (!o) return <PageSkeleton />;
  const by = o.alerts_by_status;
  const total = Object.values(by).reduce((a, b) => a + b, 0);
  const decided = (by.safe ?? 0) + (by.suspicious ?? 0) + (by.locked ?? 0);

  return (
    <>
      <PageHeader title="Alerts" subtitle="Days where someone's behaviour moved far from their normal. Review each and decide." />
      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <KpiCard icon={ShieldAlert} label="All alerts" value={total} sub="Since the first upload" tone="indigo" />
        <KpiCard icon={Clock} label="Needs a decision" value={by.open ?? 0} sub="Open, waiting for you" tone={by.open ? "red" : "green"} />
        <KpiCard icon={ShieldCheck} label="Marked safe" value={by.safe ?? 0} sub="Reviewed, nothing wrong" tone="green" />
        <KpiCard icon={CheckCircle2} label="Decided" value={decided} sub={`${by.suspicious ?? 0} suspicious · ${by.locked ?? 0} lock requested`} tone="violet" />
      </div>

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-4">
          <Segmented options={TABS} value={status} onChange={(v) => set({ status: v === "open" ? null : v, page: null })} />
          <div className="relative w-full sm:w-72">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <Input value={user} onChange={(e) => setUser(e.target.value)} placeholder="Filter by exact user ID" aria-label="Filter by user ID" className="pl-9 pr-8" />
            {user && <button onClick={() => setUser("")} className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600" aria-label="Clear filter"><X className="h-4 w-4" /></button>}
          </div>
        </div>
        {list.error && !list.data ? <ErrorState message={list.error} onRetry={list.reload} /> : !list.data ? <div className="p-6"><PageSkeleton /></div> : list.data.items.length === 0 ? (
          <EmptyState title={status === "open" && !duser ? "Nothing waiting" : "No alerts match"} body={status === "open" && !duser ? `No open alerts. An alert appears when a day is riskier than ${o.alert_threshold}% of days.` : "Try another status or clear the user filter."} />
        ) : (
          <>
            <TableWrap min={820}>
              <thead><tr><th className={th}>Alert</th><th className={th}>User</th><th className={th}>Risk</th><th className={th}>Main reason</th><th className={th}>Day</th><th className={th}>Status</th></tr></thead>
              <tbody>
                {list.data.items.map((a) => (
                  <tr key={a.id} onClick={() => nav(`/alerts/${a.id}`)} className="cursor-pointer hover:bg-slate-50/80">
                    <td className={`${td} font-mono text-xs`}><Link to={`/alerts/${a.id}`} className="text-slate-700 hover:text-teal-700">#{a.id}</Link></td>
                    <td className={td}><span className="font-medium text-slate-900">{a.user_id}</span>{a.user_email && <span className="block text-xs text-slate-500">{a.user_email}</span>}</td>
                    <td className={td}><div className="flex flex-col gap-1"><RiskScore risk={a.risk} threshold={o.alert_threshold} showBar /><Parts drift={a.drift_risk} model={a.model_risk} /></div></td>
                    <td className={`${td} max-w-72`}><TopReason alert={a} /></td>
                    <td className={`${td} whitespace-nowrap`}>{fmtDay(a.date)}</td>
                    <td className={td}><StatusBadge status={a.status} /></td>
                  </tr>
                ))}
              </tbody>
            </TableWrap>
            <Pagination page={page} pageSize={SIZE} total={list.data.total} onPage={(p) => set({ page: p === 1 ? null : String(p) })} />
          </>
        )}
      </Card>
    </>
  );
}
