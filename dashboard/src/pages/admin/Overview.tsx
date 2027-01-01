import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, CheckCircle2, Database, Play, ShieldAlert, Sparkles, Unplug, Upload, Users } from "lucide-react";
import { useOrg, useToast } from "@/context.tsx";
import { api } from "@/lib/api.ts";
import { ago, band, fmtDay, fmtInt, plural } from "@/lib/format.ts";
import type { Alert, ModelStatus, Page, ScoreRun, UserSummary } from "@/lib/types.ts";
import { Button, Card, CardHeader, EmptyState, InfoNote, KpiCard, LinkButton, PageHeader, PageSkeleton, RiskScore, TableWrap, td, th, useAction, useLoad } from "@/components/ui.tsx";
import { Parts, TopReason } from "@/components/bits.tsx";
import { RiskDonut } from "@/components/charts.tsx";


export function Overview() {
  const { overview: o, refresh, error } = useOrg();
  const toast = useToast();
  const nav = useNavigate();
  const count = o?.open_alerts ?? 0;
  const queue = useLoad(() => api.get<Page<Alert>>("/alerts", { status: "open", limit: 8 }), [count]);
  const users = useLoad(() => api.get<Page<UserSummary>>("/users", { limit: 200, sort: "risk" }), [o?.last_score_run?.id]);
  const model = useLoad(() => api.get<ModelStatus>("/model"), []);
  const score = useAction();
  const [ran, setRan] = useState<ScoreRun | null>(null);

  if (!o) return error ? <InfoNote tone="red">{error}</InfoNote> : <PageSkeleton />;

  async function scoreNow() {
    const run = await score.run(() => api.post<ScoreRun>("/scoring/run"));
    if (run) { setRan(run); refresh(); queue.reload(); users.reload(); model.reload(); toast("success", "Scoring finished", `${plural(run.alerts_created, "new alert")} raised.`); }
  }

  const noData = o.events_total === 0;
  const run = o.last_score_run;
  const items = users.data?.items ?? [];
  const bands = { calm: 0, watch: 0, high: 0 };
  items.forEach((u) => { if (u.latest_risk != null) bands[band(u.latest_risk, o.alert_threshold)]++; });
  const scoredUsers = bands.calm + bands.watch + bands.high;
  const first = queue.data?.items[0];

  return (
    <>
      <PageHeader
        title="Overview"
        subtitle={`${o.name} · alerts start at risk ${o.alert_threshold}`}
        meta={<>
          <span>Latest activity in the data: <b className="text-slate-700">{fmtDay(o.last_event_at)}</b></span>
          <span>Last uploaded: <b className="text-slate-700">{ago(o.last_ingest_at)}</b></span>
          <span>Last scored: <b className="text-slate-700">{run ? ago(run.finished_at ?? run.started_at) : "never"}</b></span>
        </>}
        actions={<>
          <LinkButton to="/data-sources/upload" icon={Upload}>Upload data</LinkButton>
          <Button icon={Play} busy={score.busy} disabled={noData} onClick={() => void scoreNow()}>Score now</Button>
        </>}
      />

      <div className="space-y-3 empty:hidden">
        {score.error && <InfoNote tone="red"><b>Scoring did not finish.</b> {score.error}</InfoNote>}
        {ran && <InfoNote tone="green" icon={CheckCircle2}><b>Scored.</b> {plural(ran.user_days_scored, "user-day")} scored, {plural(ran.alerts_created, "new alert")}, {plural(ran.alerts_updated, "alert")} updated.{ran.note ? ` ${ran.note}` : ""}</InfoNote>}
        {run?.status === "failed" && <InfoNote tone="red"><b>The last scoring run failed.</b> {run.error ?? "Press Score now to try again."}</InfoNote>}
        {!o.lock_callback_configured && !noData && <InfoNote tone="amber" icon={Unplug}><b>Lock is not connected yet.</b> You can mark alerts Safe or Suspicious. To use Lock, add the address of your own system in <Link className="font-medium underline" to="/settings?tab=lock">Settings</Link>. Drift Mining never locks an account itself.</InfoNote>}
      </div>

      {noData ? (
        <Card className="mt-6">
          <EmptyState icon={Database} title="No activity yet" body="Upload an export of your users' activity (a CSV file). Drift Mining learns each person's normal and shows who drifts away from it."
            action={<LinkButton to="/data-sources/upload" variant="primary" icon={Upload}>Upload your first file</LinkButton>} />
          <ol className="mx-auto grid max-w-3xl gap-4 border-t border-slate-100 px-6 py-6 text-sm sm:grid-cols-3">
            {[["Upload", "Export your log as CSV and drop it in. We check it first."], ["Review", "A short list of people whose behaviour has changed appears."], ["Decide", "Mark each Safe, Suspicious, or ask your system to lock."]].map(([t, b], i) => (
              <li key={t} className="flex gap-3"><span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-teal-50 text-xs font-semibold text-teal-700">{i + 1}</span><span><b className="block text-slate-900">{t}</b><span className="text-slate-500">{b}</span></span></li>
            ))}
          </ol>
        </Card>
      ) : (
        <>
          <div className="mb-6 mt-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
            <KpiCard icon={ShieldAlert} label="Needs a decision" value={fmtInt(o.open_alerts)} sub={o.open_alerts ? "Open alerts to review" : "All caught up"} tone={o.open_alerts ? "red" : "green"} to="/alerts?status=open" />
            <KpiCard icon={Users} label="Users monitored" value={fmtInt(o.users)} sub="Each compared with their own past" tone="indigo" to="/users" />
            <KpiCard icon={Database} label="Events in the last 24 h" value={fmtInt(o.events_last_24h)} sub={`${fmtInt(o.events_total)} events held in total`} tone="blue" to="/data-sources" />
            <KpiCard icon={CheckCircle2} label="Decided so far" value={fmtInt((o.alerts_by_status.safe ?? 0) + (o.alerts_by_status.suspicious ?? 0) + (o.alerts_by_status.locked ?? 0))}
              sub={`${o.alerts_by_status.safe ?? 0} safe · ${o.alerts_by_status.suspicious ?? 0} suspicious · ${o.alerts_by_status.locked ?? 0} lock`} tone="green" to="/alerts?status=all" />
          </div>

          <div className="grid gap-6 xl:grid-cols-[1.7fr_1fr]">
            <Card className="min-w-0">
              <CardHeader title="Needs a decision" subtitle="Highest risk first" action={first ? <LinkButton to={`/alerts/${first.id}`} size="sm" variant="primary" icon={ArrowRight}>Review the first</LinkButton> : <LinkButton to="/alerts?status=all" size="sm">All alerts</LinkButton>} />
              {queue.error && <div className="p-4"><InfoNote tone="red">{queue.error}</InfoNote></div>}
              {queue.data && queue.data.items.length === 0 && <EmptyState icon={CheckCircle2} title="Nothing waiting" body={`No open alerts. An alert appears when someone's day is riskier than ${o.alert_threshold}% of this organisation's days.`} />}
              {queue.data && queue.data.items.length > 0 && (
                <TableWrap min={640}>
                  <thead><tr><th className={th}>User</th><th className={th}>Risk</th><th className={th}>Main reason</th><th className={th}>Day</th></tr></thead>
                  <tbody>
                    {queue.data.items.map((a) => (
                      <tr key={a.id} onClick={() => nav(`/alerts/${a.id}`)} className="cursor-pointer hover:bg-slate-50/80">
                        <td className={td}><Link to={`/alerts/${a.id}`} className="font-medium text-slate-900 hover:text-teal-700">{a.user_id}</Link></td>
                        <td className={td}><div className="flex flex-col gap-1"><RiskScore risk={a.risk} threshold={o.alert_threshold} showBar /><Parts drift={a.drift_risk} model={a.model_risk} /></div></td>
                        <td className={`${td} max-w-64`}><TopReason alert={a} /></td>
                        <td className={`${td} whitespace-nowrap`}>{fmtDay(a.date)}</td>
                      </tr>
                    ))}
                  </tbody>
                </TableWrap>
              )}
              {queue.data && queue.data.total > queue.data.items.length && <p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">{queue.data.total - queue.data.items.length} more waiting. <Link to="/alerts?status=open" className="font-medium text-teal-700 hover:underline">See all open alerts</Link></p>}
            </Card>

            <div className="space-y-6">
              <Card>
                <CardHeader title="Where users stand" subtitle="Latest scored day, against your alert level" />
                <div className="px-5 py-5">
                  <RiskDonut calm={bands.calm} watch={bands.watch} high={bands.high} />
                  {users.data && users.data.total > items.length && <p className="mt-3 text-xs text-slate-400">Showing the {items.length} highest of {fmtInt(users.data.total)} users.</p>}
                  {scoredUsers === 0 && users.data && <p className="mt-3 text-center text-xs text-slate-500">No one has a score yet. Scores start once there is enough history.</p>}
                </div>
              </Card>
              <Card>
                <CardHeader title="How risk is worked out" icon={Sparkles} />
                <div className="space-y-3 px-5 py-4 text-sm text-slate-600">
                  <p>Risk is a rank from 0 to 100: how unusual a day is against all days in this organisation. It blends two scores.</p>
                  <p><b className="text-indigo-600">Drift</b>: how far a person is from their own normal and their peers.</p>
                  <p>{model.data?.enabled && model.data.in_use ? <><b className="text-red-600">Model</b>: a learned model counts for {Math.round(model.data.weight * 100)}% (version {model.data.in_use.version}).</> : model.data && !model.data.eligibility.enough ? <><b className="text-red-600">Model</b>: not ready yet. It trains itself after {model.data.eligibility.need_days} scored days ({model.data.eligibility.have_days} so far).</> : <><b className="text-red-600">Model</b>: switched off or not trained yet.</>}</p>
                  <Link to="/settings?tab=detection" className="inline-flex items-center gap-1 text-xs font-medium text-teal-700 hover:underline">Detection settings <ArrowRight className="h-3 w-3" /></Link>
                </div>
              </Card>
            </div>
          </div>
        </>
      )}
    </>
  );
}
