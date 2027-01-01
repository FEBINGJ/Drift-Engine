import { Link, useParams } from "react-router-dom";
import { CalendarDays, ShieldAlert, TrendingUp, Users as UsersIcon } from "lucide-react";
import { useOrg } from "@/context.tsx";
import { api } from "@/lib/api.ts";
import { fmtDay } from "@/lib/format.ts";
import type { UserDetail } from "@/lib/types.ts";
import { Avatar, BackLink, Card, CardHeader, EmptyState, ErrorState, KpiCard, PageSkeleton, RiskScore, StatusBadge, TableWrap, td, th, useLoad } from "@/components/ui.tsx";
import { RiskTrace } from "@/components/charts.tsx";
import { Parts } from "@/components/bits.tsx";

export function UserProfile() {
  const { userId = "" } = useParams();
  const { overview: o } = useOrg();
  const { data: u, error, reload } = useLoad(() => api.get<UserDetail>(`/users/${encodeURIComponent(userId)}`, { days: 90 }), [userId]);
  if (error && !u) return <><BackLink to="/users">All users</BackLink><ErrorState message={error} onRetry={reload} /></>;
  if (!u || !o) return <PageSkeleton />;
  const scored = u.risk_series.filter((p) => p.scored);
  const details = [u.email, u.role, u.department, u.group && `peer group ${u.group}`].filter(Boolean).join(" · ");

  return (
    <>
      <BackLink to="/users">All users</BackLink>
      <div className="mb-6 flex flex-wrap items-center gap-4">
        <Avatar name={u.user_id} className="h-14 w-14 text-lg" />
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{u.user_id}</h1>
          <p className="mt-0.5 text-sm text-slate-500">{details || "No profile details uploaded."}</p>
        </div>
      </div>

      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <KpiCard icon={TrendingUp} label="Latest risk" value={u.latest_risk != null ? <RiskScore risk={u.latest_risk} threshold={o.alert_threshold} /> : "none"} sub={u.latest_date ? `Day ${fmtDay(u.latest_date)}` : "Not scored yet"} tone="teal" />
        <KpiCard icon={ShieldAlert} label="Highest, last 30 days" value={u.max_risk_30d != null ? <RiskScore risk={u.max_risk_30d} threshold={o.alert_threshold} /> : "none"} sub={`Alert level ${o.alert_threshold}`} tone="amber" />
        <KpiCard icon={ShieldAlert} label="Open alerts" value={u.open_alerts} sub={u.open_alerts ? "Waiting for a decision" : "Nothing waiting"} tone={u.open_alerts ? "red" : "green"} to={u.open_alerts ? `/alerts?status=open&user=${encodeURIComponent(u.user_id)}` : undefined} />
        <KpiCard icon={u.group ? UsersIcon : CalendarDays} label={u.group ? "Peer group" : "Scored days"} value={u.group ?? scored.length} sub={u.group ? "Compared with the same group" : "In the last 90 days"} tone="indigo" />
      </div>

      <Card className="mb-6">
        <CardHeader title="Risk over time" subtitle="Last 90 days. Dots mark alert days; the dashed line is your alert level." />
        <div className="px-3 pb-4 sm:px-5">
          {scored.length < 2 ? <EmptyState title="Not scored yet" body="A user needs about two weeks of activity before a baseline exists. Upload more history to see a trace." /> :
            <RiskTrace points={u.risk_series} threshold={o.alert_threshold} alertDays={u.alerts.map((a) => a.date)} height={290} />}
        </div>
      </Card>

      <Card>
        <CardHeader title="Alerts for this user" />
        {u.alerts.length === 0 ? <p className="px-5 pb-5 text-sm text-slate-500">No alerts in the kept history.</p> : (
          <TableWrap min={560}>
            <thead><tr><th className={th}>Alert</th><th className={th}>Day</th><th className={th}>Risk</th><th className={th}>Status</th></tr></thead>
            <tbody>
              {u.alerts.map((a) => (
                <tr key={a.id} className="hover:bg-slate-50/80">
                  <td className={`${td} font-mono text-xs`}><Link to={`/alerts/${a.id}`} className="text-teal-700 hover:underline">#{a.id}</Link></td>
                  <td className={td}>{fmtDay(a.date)}</td>
                  <td className={td}><div className="flex flex-col gap-1"><RiskScore risk={a.risk} threshold={o.alert_threshold} /><Parts drift={a.drift_risk} model={a.model_risk} /></div></td>
                  <td className={td}><StatusBadge status={a.status} /></td>
                </tr>
              ))}
            </tbody>
          </TableWrap>
        )}
      </Card>
    </>
  );
}
