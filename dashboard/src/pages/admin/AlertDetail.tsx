import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowRight, Ban, CheckCircle2, Eye, Lock, RefreshCw, ShieldCheck, TriangleAlert } from "lucide-react";
import { useOrg, useToast } from "@/context.tsx";
import { api } from "@/lib/api.ts";
import { normaliseFactors } from "@/lib/factors.ts";
import { actionLabel, fmtDay, fmtTime } from "@/lib/format.ts";
import type { Alert, AlertDetail as AlertDetailT, Page, UserDetail } from "@/lib/types.ts";
import { cn } from "@/lib/cn.ts";
import { BackLink, Button, Card, CardHeader, ErrorState, InfoNote, LinkButton, PageHeader, PageSkeleton, RiskScore, Skeleton, StatusBadge, Textarea, useAction, useLoad } from "@/components/ui.tsx";
import { RiskTrace } from "@/components/charts.tsx";
import { Parts } from "@/components/bits.tsx";

type Choice = "safe" | "suspicious" | "lock";

const CHOICES: { id: Choice; title: string; body: string; icon: typeof ShieldCheck; ring: string; dot: string }[] = [
  { id: "safe", title: "Safe", body: "This is normal for this user. Closes the alert.", icon: ShieldCheck, ring: "border-emerald-500 bg-emerald-50/60", dot: "bg-emerald-500" },
  { id: "suspicious", title: "Suspicious", body: "Keep an eye on it. Nothing is locked.", icon: Eye, ring: "border-amber-500 bg-amber-50/60", dot: "bg-amber-500" },
  { id: "lock", title: "Lock the account", body: "Asks your own system to lock it. Drift Mining never locks anything itself.", icon: Lock, ring: "border-red-500 bg-red-50/60", dot: "bg-red-500" },
];

export function AlertDetail() {
  const { id } = useParams();
  const { overview, refresh } = useOrg();
  const toast = useToast();
  const alert = useLoad(() => api.get<AlertDetailT>(`/alerts/${id}`), [id]);
  const user = useLoad(async () => (alert.data ? api.get<UserDetail>(`/users/${encodeURIComponent(alert.data.user_id)}`, { days: 60 }) : null), [alert.data?.user_id]);
  const next = useLoad(() => api.get<Page<Alert>>("/alerts", { status: "open", limit: 5 }), [alert.data?.status]);
  const [choice, setChoice] = useState<Choice>("suspicious");
  const [note, setNote] = useState("");
  const [justDecided, setJustDecided] = useState(false);
  const decide = useAction();
  const retry = useAction();

  if (alert.error && !alert.data) return <><BackLink to="/alerts">All alerts</BackLink><ErrorState message={alert.error} onRetry={alert.reload} /></>;
  if (!alert.data || !overview) return <PageSkeleton />;
  const a = alert.data;
  const th = overview.alert_threshold;
  const factors = normaliseFactors(a.top_factors, a.signal);
  const canLock = overview.lock_callback_configured;
  const locked = a.status === "locked";
  const nextOpen = next.data?.items.find((x) => x.id !== a.id) ?? null;
  const marks = user.data ? user.data.alerts.map((x) => x.date) : [a.date];
  const points = user.data?.risk_series ?? a.recent_risk.map((p) => ({ date: p.date, risk: p.risk, drift_risk: null, model_risk: null, signal: null, scored: true }));

  async function submit() {
    const out = await decide.run(() => api.post<Alert>(`/alerts/${a.id}/decision`, { action: choice, note: note.trim() || null }));
    if (out) {
      setNote(""); setJustDecided(true); alert.reload(); refresh();
      toast("success", choice === "lock" ? "Lock requested" : choice === "safe" ? "Marked safe" : "Marked suspicious");
    }
  }
  async function retryLock() {
    const out = await retry.run(() => api.post<Alert>(`/alerts/${a.id}/retry-lock`));
    if (out) { alert.reload(); refresh(); }
  }

  const nextBtn = nextOpen ? (
    <LinkButton to={`/alerts/${nextOpen.id}`} variant="primary" icon={ArrowRight}>Next open alert: {nextOpen.user_id}</LinkButton>
  ) : <LinkButton to="/alerts" variant="secondary">Back to all alerts</LinkButton>;

  return (
    <>
      <BackLink to="/alerts">All alerts</BackLink>
      <PageHeader
        title={<span className="flex flex-wrap items-center gap-3">Alert #{a.id}<StatusBadge status={a.status} /></span>}
        subtitle={<>
          <Link to={`/users/${encodeURIComponent(a.user_id)}`} className="font-medium text-teal-700 hover:underline">{a.user_id}</Link>
          {a.user_email ? ` · ${a.user_email}` : ""} · day {fmtDay(a.date)} · raised {fmtTime(a.created_at)}
        </>}
        actions={nextOpen && a.status !== "open" && !justDecided ? nextBtn : undefined}
      />

      {justDecided && a.status !== "open" && (
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3">
          <p className="flex items-center gap-2 text-sm font-medium text-emerald-900"><CheckCircle2 className="h-4 w-4" />Decision saved.{(next.data?.total ?? 0) > 1 || (next.data && next.data.total === 1 && nextOpen) ? ` ${next.data?.total} alert${next.data?.total === 1 ? "" : "s"} still waiting.` : " Nothing else is waiting."}</p>
          {nextBtn}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-6">
          <Card className="p-5">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <p className="text-xs font-medium text-slate-500">Risk for this day</p>
                <div className="mt-1 flex items-center gap-3"><RiskScore risk={a.risk} threshold={th} showBar /></div>
                <div className="mt-1.5"><Parts drift={a.drift_risk} model={a.model_risk} /></div>
              </div>
              <p className="max-w-sm text-xs leading-relaxed text-slate-500">
                A rank, not a probability. {a.risk.toFixed(1)} means this day was riskier than {a.risk.toFixed(1)}% of the scored days in this organisation.
              </p>
            </div>
          </Card>

          <Card>
            <CardHeader title="Last 60 days" subtitle="Alert days are marked. The dashed line is your alert level." />
            <div className="px-3 pb-4 sm:px-5">
              {user.loading && !user.data ? <Skeleton className="h-64 w-full" /> : <RiskTrace points={points} threshold={th} alertDays={marks} height={270} />}
            </div>
          </Card>

          <Card>
            <CardHeader title="What stood out" subtitle={a.signal === "drift" ? "A slow change: the last days differ from the weeks before." : a.signal === "spike" ? "A sudden change: this day differs from this user's recent days." : undefined} />
            <div className="px-5 pb-5">
              {factors.length === 0 ? (
                <p className="text-sm text-slate-500">This day scored high without one clear reason. Look at the trace and at what the user did.</p>
              ) : (
                <ul className="space-y-4">
                  {factors.map((f) => (
                    <li key={f.label + f.source}>
                      <div className="flex items-baseline justify-between gap-3">
                        <p className="text-sm font-medium text-slate-900">{f.label} <span className="font-normal text-slate-500">· {f.group}</span></p>
                        <span className="text-sm font-semibold tabular-nums text-slate-700">{Math.round(f.share * 100)}%</span>
                      </div>
                      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-slate-100" aria-hidden="true">
                        <div className={cn("h-full rounded-full", f.source === "model" ? "bg-red-400" : "bg-indigo-500")} style={{ width: `${Math.max(2, Math.round(f.share * 100))}%` }} />
                      </div>
                      <p className="mt-1 text-xs text-slate-600">{f.text}</p>
                    </li>
                  ))}
                </ul>
              )}
              {factors.some((f) => f.source === "model") && <p className="mt-4 text-xs text-slate-500">Red bars come from the organisation's model, blue ones from the drift score.</p>}
            </div>
          </Card>

          {a.history.length > 0 && (
            <Card>
              <CardHeader title="What has been done" />
              <ol className="space-y-4 px-5 pb-5">
                {a.history.map((h, i) => (
                  <li key={i} className="relative border-l-2 border-slate-200 pl-4">
                    <span className="absolute -left-[5px] top-1.5 h-2 w-2 rounded-full bg-teal-500" />
                    <p className="text-sm font-medium text-slate-900">{actionLabel(h.action)} <span className="ml-1 text-xs font-normal text-slate-500">{fmtTime(h.at)}</span></p>
                    {typeof h.detail?.note === "string" && h.detail.note && <p className="mt-0.5 text-sm text-slate-700">{h.detail.note}</p>}
                    {typeof h.detail?.result === "string" && <p className="mt-0.5 text-xs text-slate-500">{h.detail.result}</p>}
                  </li>
                ))}
              </ol>
            </Card>
          )}
        </div>

        <aside className="no-print lg:sticky lg:top-20 lg:self-start" aria-labelledby="decision-h">
          <Card className="p-5">
            <h2 id="decision-h" className="text-base font-semibold text-slate-900">{a.status === "open" ? "Your decision" : "Decision"}</h2>
            {locked ? (
              <div className="mt-3 space-y-3 text-sm text-slate-700">
                <p>Lock requested{a.decided_at ? ` ${fmtTime(a.decided_at)}` : ""}{a.decided_by ? ` by ${a.decided_by}` : ""}. Drift Mining asked your system to lock this account.</p>
                {a.lock_delivery === "delivered" && <InfoNote tone="green" icon={CheckCircle2}><b>Your system received the request.</b>{a.lock_detail && <p className="mt-1">{a.lock_detail}</p>}</InfoNote>}
                {a.lock_delivery === "failed" && (
                  <InfoNote tone="red" icon={TriangleAlert}>
                    <b>Your system did not accept the request.</b>
                    <p className="mt-1">{(a.lock_detail ?? "No answer").replace(/\.?\s*$/, ".")} The decision is saved. Fix the address in Settings, then send it again.</p>
                    <div className="mt-2 flex flex-wrap gap-2">
                      <Button size="sm" variant="danger" icon={RefreshCw} busy={retry.busy} onClick={retryLock}>Send the request again</Button>
                      <LinkButton to="/settings?tab=lock" size="sm" variant="secondary">Lock settings</LinkButton>
                    </div>
                  </InfoNote>
                )}
                {retry.error && <InfoNote tone="red">{retry.error}</InfoNote>}
                {a.note && <p><b>Note:</b> {a.note}</p>}
                {a.status === "locked" && <div className="pt-1">{nextBtn}</div>}
              </div>
            ) : (
              <div className="mt-3">
                {a.status !== "open" && <p className="mb-3 text-xs text-slate-500">Currently {a.status}{a.note ? `: ${a.note}` : ""}. You can change it.</p>}
                <div role="radiogroup" aria-label="Decision" className="space-y-2">
                  {CHOICES.map((c) => {
                    const disabled = c.id === "lock" && !canLock;
                    const on = choice === c.id;
                    return (
                      <label key={c.id} className={cn("flex cursor-pointer gap-3 rounded-lg border p-3 transition-colors", on ? c.ring : "border-slate-200 hover:border-slate-300", disabled && "cursor-not-allowed opacity-60")}>
                        <input type="radio" name="decision" className="sr-only" checked={on} disabled={disabled} onChange={() => setChoice(c.id)} />
                        <span className={cn("mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border", on ? "border-transparent " + c.dot : "border-slate-300")}>{on && <span className="h-1.5 w-1.5 rounded-full bg-white" />}</span>
                        <span className="min-w-0">
                          <span className="flex items-center gap-1.5 text-sm font-medium text-slate-900"><c.icon className="h-4 w-4" />{c.title}</span>
                          <span className="mt-0.5 block text-xs text-slate-600">{disabled ? "Needs the address of your own system first. Add it in Settings, under Lock." : c.body}</span>
                        </span>
                      </label>
                    );
                  })}
                </div>
                {!canLock && <p className="mt-2 text-xs"><Link to="/settings?tab=lock" className="font-medium text-teal-700 hover:underline">Set up the lock address</Link></p>}
                <label htmlFor="note" className="mt-4 block text-sm font-medium text-slate-800">Note <span className="font-normal text-slate-500">(optional)</span></label>
                <Textarea id="note" rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Why you decided this. It is shown in the activity log, so keep it free of private details." className="mt-1" />
                {decide.error && <InfoNote tone="red" className="mt-3">{decide.error}</InfoNote>}
                <Button className="mt-4 w-full" size="lg" variant={choice === "lock" ? "danger" : choice === "safe" ? "success" : "warning"} icon={choice === "lock" ? Ban : undefined} busy={decide.busy} onClick={submit}>
                  {choice === "lock" ? "Request lock" : choice === "safe" ? "Mark safe" : "Mark suspicious"}
                </Button>
              </div>
            )}
          </Card>
        </aside>
      </div>
    </>
  );
}
