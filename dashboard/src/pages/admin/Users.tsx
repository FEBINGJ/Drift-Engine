import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Search, X } from "lucide-react";
import { useOrg } from "@/context.tsx";
import { api } from "@/lib/api.ts";
import { fmtDay } from "@/lib/format.ts";
import type { Page, UserSummary } from "@/lib/types.ts";
import { Avatar, Card, EmptyState, ErrorState, Input, PageHeader, PageSkeleton, Pagination, RiskScore, Segmented, TableWrap, td, th, useDebounced, useLoad } from "@/components/ui.tsx";

const SIZE = 25;

export function UsersPage() {
  const { overview: o } = useOrg();
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const sort = sp.get("sort") === "user" ? "user" : "risk";
  const page = Math.max(1, Number(sp.get("page") ?? 1) || 1);
  const [q, setQ] = useState(sp.get("search") ?? "");
  const dq = useDebounced(q.trim(), 300);
  const set = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(sp);
    for (const [k, v] of Object.entries(patch)) { if (v) next.set(k, v); else next.delete(k); }
    setSp(next, { replace: true });
  };
  useEffect(() => { if ((sp.get("search") ?? "") !== dq) set({ search: dq || null, page: null }); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [dq]);
  const list = useLoad(() => api.get<Page<UserSummary>>("/users", { search: dq, sort, limit: SIZE, offset: (page - 1) * SIZE }), [dq, sort, page]);
  if (!o) return <PageSkeleton />;

  return (
    <>
      <PageHeader title="Users" subtitle="Everyone in your uploaded activity, with the highest recent risk first." />
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-4">
          <Segmented options={[{ id: "risk", label: "Highest risk first" }, { id: "user", label: "By user ID" }]} value={sort} onChange={(v) => set({ sort: v === "risk" ? null : v, page: null })} />
          <div className="relative w-full sm:w-72">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a user ID or e-mail" aria-label="Find a user" className="pl-9 pr-8" />
            {q && <button onClick={() => setQ("")} className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600" aria-label="Clear search"><X className="h-4 w-4" /></button>}
          </div>
        </div>
        {list.error && !list.data ? <ErrorState message={list.error} onRetry={list.reload} /> : !list.data ? <div className="p-6"><PageSkeleton /></div> : list.data.items.length === 0 ? (
          <EmptyState title={dq ? "No user matches" : "No users yet"} body={dq ? "Check the spelling or clear the search." : "Users appear when you upload activity."} />
        ) : (
          <>
            <TableWrap min={820}>
              <thead><tr><th className={th}>User</th><th className={th}>Highest risk, 30 days</th><th className={th}>Department</th><th className={th}>Peer group</th><th className={th}>Latest day</th><th className={`${th} text-right`}>Open alerts</th></tr></thead>
              <tbody>
                {list.data.items.map((u) => (
                  <tr key={u.user_id} onClick={() => nav(`/users/${encodeURIComponent(u.user_id)}`)} className="cursor-pointer hover:bg-slate-50/80">
                    <td className={td}>
                      <div className="flex items-center gap-3">
                        <Avatar name={u.user_id} />
                        <div className="min-w-0"><Link to={`/users/${encodeURIComponent(u.user_id)}`} className="font-medium text-slate-900 hover:text-teal-700">{u.user_id}</Link>{u.email && <p className="truncate text-xs text-slate-500">{u.email}</p>}</div>
                      </div>
                    </td>
                    <td className={td}>{u.max_risk_30d != null ? <RiskScore risk={u.max_risk_30d} threshold={o.alert_threshold} showBar /> : <span className="text-slate-400">Not scored yet</span>}</td>
                    <td className={td}>{u.department ?? <span className="text-slate-400">none</span>}{u.role && <p className="text-xs text-slate-500">{u.role}</p>}</td>
                    <td className={td}>{u.group ?? <span className="text-slate-400">none</span>}</td>
                    <td className={`${td} whitespace-nowrap`}>{fmtDay(u.latest_date)}</td>
                    <td className={`${td} text-right tabular-nums`}>{u.open_alerts ? <span className="font-semibold text-red-600">{u.open_alerts}</span> : <span className="text-slate-400">0</span>}</td>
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
