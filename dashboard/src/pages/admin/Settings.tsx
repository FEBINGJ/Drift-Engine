import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Building2, Database, KeyRound, Lock, ShieldCheck, SlidersHorizontal, Unplug } from "lucide-react";
import { useSession } from "@/auth.tsx";
import { useOrg, useToast } from "@/context.tsx";
import { api } from "@/lib/api.ts";
import { ago, fmtDay, fmtInt, fmtTime } from "@/lib/format.ts";
import type { ModelStatus, Org, OrgUpdated } from "@/lib/types.ts";
import { ChangePassword } from "@/components/ChangePassword.tsx";
import { Badge, Button, Card, CardHeader, Field, InfoNote, Input, Loaded, Modal, PageHeader, Progress, Secret, TableWrap, Tabs, Toggle, td, th, useAction, useLoad } from "@/components/ui.tsx";
import { cn } from "@/lib/cn.ts";

type Tab = "general" | "detection" | "lock" | "access" | "privacy" | "security";
const TABS: { id: Tab; label: string; icon: typeof Building2 }[] = [
  { id: "general", label: "General", icon: Building2 },
  { id: "detection", label: "Detection", icon: SlidersHorizontal },
  { id: "lock", label: "Lock callback", icon: Unplug },
  { id: "access", label: "Data access", icon: Database },
  { id: "privacy", label: "Privacy", icon: ShieldCheck },
  { id: "security", label: "Security", icon: KeyRound },
];

const LEVELS = [
  { v: "high", label: "Early warning", note: "About the top 5% of days become alerts. More to review, fewer missed." },
  { v: "medium", label: "Balanced", note: "About the top 2% of days become alerts." },
  { v: "low", label: "Only the clearest", note: "About the top 0.5% of days become alerts. Few alerts, some missed." },
] as const;

interface Shown { title: string; label: string; value: string; extra: string }

export function Settings() {
  const { me } = useSession();
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab");
  const tab: Tab = TABS.some((t) => t.id === raw) ? (raw as Tab) : "general";
  const orgId = me?.org_id ?? "";
  const state = useLoad(() => api.get<Org>(`/orgs/${orgId}`), [orgId]);
  return (
    <>
      <PageHeader title="Settings" subtitle={state.data ? `Manage configuration for ${state.data.name}.` : "Manage configuration for your organisation."} />
      <Tabs tabs={TABS} value={tab} onChange={(t) => setParams({ tab: t }, { replace: true })} className="mb-6" />
      <Loaded state={state}>
        {(org) => (
          <div className="max-w-4xl">
            {tab === "general" && <General org={org} reload={state.reload} />}
            {tab === "detection" && <Detection org={org} reload={state.reload} />}
            {tab === "lock" && <LockTab org={org} reload={state.reload} />}
            {tab === "access" && <AccessTab org={org} />}
            {tab === "privacy" && <Privacy />}
            {tab === "security" && <Security />}
          </div>
        )}
      </Loaded>
    </>
  );
}

/* ---------------- General ---------------- */
function General({ org, reload }: { org: Org; reload: () => void }) {
  const { refresh } = useOrg();
  const toast = useToast();
  const [tz, setTz] = useState(org.timezone);
  const act = useAction();
  async function save() {
    const out = await act.run(() => api.patch<OrgUpdated>(`/orgs/${org.org_id}`, { timezone: tz.trim() }));
    if (out) { toast("success", "Time zone saved", "It applies from the next scoring run."); reload(); refresh(); }
  }
  return (
    <Card>
      <CardHeader title="General settings" subtitle="Your organisation's profile. The name and kind of data are set by the platform owner." />
      <div className="grid gap-4 p-5 sm:grid-cols-2">
        <Field label="Organisation name"><Input value={org.name} disabled /></Field>
        <Field label="Organisation ID"><Input value={org.org_id} disabled className="font-mono" /></Field>
        <Field label="Kind of activity data"><Input value={org.profile === "workspace" ? "Workspace-style (documents, mail, sign-ins)" : "CERT-style (logons, devices, files, web)"} disabled /></Field>
        <Field label="Time zone" hint="Decides what counts as working hours. Example: Asia/Kolkata">
          <Input value={tz} onChange={(e) => setTz(e.target.value)} />
        </Field>
        {act.error && <div className="sm:col-span-2"><InfoNote tone="red">{act.error}</InfoNote></div>}
      </div>
      <div className="flex justify-end border-t border-slate-100 px-5 py-3">
        <Button busy={act.busy} disabled={tz.trim() === org.timezone || tz.trim() === ""} onClick={save}>Save changes</Button>
      </div>
    </Card>
  );
}

/* ---------------- Detection: alert level + model ---------------- */
function Detection({ org, reload }: { org: Org; reload: () => void }) {
  const { refresh } = useOrg();
  const toast = useToast();
  const [level, setLevel] = useState<string>(org.sensitivity);
  const act = useAction();
  async function save() {
    const out = await act.run(() => api.patch<OrgUpdated>(`/orgs/${org.org_id}`, { sensitivity: level }));
    if (out) { toast("success", "Alert level saved", "A new level applies from the next scoring run."); reload(); refresh(); }
  }
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Alert level" subtitle={<>Risk is a rank among your own days, so the level decides how many days become alerts, not how bad they are. Right now alerts start at risk <b>{Math.round(org.alert_threshold)}</b>.</>} />
        <div role="radiogroup" aria-label="Alert level" className="grid gap-2 p-5">
          {LEVELS.map((l) => (
            <label key={l.v} className={cn("flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition", level === l.v ? "border-teal-500 bg-teal-50/50" : "border-slate-200 hover:bg-slate-50")}>
              <input type="radio" name="lvl" className="mt-1 accent-teal-600" checked={level === l.v} onChange={() => setLevel(l.v)} />
              <span><b className="block text-sm text-slate-900">{l.label}</b><span className="text-xs text-slate-500">{l.note}</span></span>
            </label>
          ))}
          {act.error && <InfoNote tone="red">{act.error}</InfoNote>}
        </div>
        <div className="flex justify-end border-t border-slate-100 px-5 py-3"><Button busy={act.busy} disabled={level === org.sensitivity} onClick={save}>Save alert level</Button></div>
      </Card>
      <ModelPanel />
    </div>
  );
}

function Meter({ label, have, need }: { label: string; have: number; need: number }) {
  const pct = Math.min(100, Math.round((have / need) * 100));
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs"><span className="text-slate-600">{label}</span><span className="tabular-nums text-slate-900">{fmtInt(have)} of {fmtInt(need)}</span></div>
      <Progress value={pct} tone={have >= need ? "green" : "teal"} />
    </div>
  );
}

function ModelPanel() {
  const { refresh } = useOrg();
  const toast = useToast();
  const state = useLoad(() => api.get<ModelStatus>("/model"), []);
  const m = state.data;
  const [enabled, setEnabled] = useState(true);
  const [weight, setWeight] = useState(70);
  const save = useAction();
  const train = useAction();

  useEffect(() => { if (m) { setEnabled(m.enabled); setWeight(Math.round(m.weight * 100)); } }, [m?.enabled, m?.weight]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!m?.training) return; const t = setInterval(state.reload, 2000); return () => clearInterval(t); }, [m?.training, state.reload]);
  const [wasTraining, setWasTraining] = useState(false);
  useEffect(() => {
    if (!m) return;
    if (m.training) setWasTraining(true);
    else if (wasTraining) { setWasTraining(false); refresh(); toast("success", "Model training finished", "Everyone has been scored again with it."); }
  }, [m?.training]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Loaded state={state}>
      {(mm) => {
        const dirty = enabled !== mm.enabled || weight !== Math.round(mm.weight * 100);
        const e = mm.eligibility;
        async function apply() {
          const out = await save.run(() => api.patch<ModelStatus>("/model", { enabled, weight: weight / 100 }));
          if (out) { toast("success", "Model settings saved", "They apply from the next scoring run."); state.reload(); }
        }
        async function trainNow() {
          const out = await train.run(() => api.post<ModelStatus>("/model/train"));
          if (out) state.reload();
        }
        return (
          <>
            <Card>
              <CardHeader title="Detection model" subtitle="Besides the drift score, Drift Mining can learn this organisation's own idea of normal and score every day with it too. It is trained here, on your data only, and never shared." />
              <div className="space-y-4 p-5">
                {!mm.torch_available && <InfoNote tone="amber"><b>Training is not available.</b> PyTorch is not installed on the server, so only the drift score is used. Install it with <code>python -m pip install torch</code> and restart the server.</InfoNote>}
                {mm.training && <InfoNote tone="blue"><b>Training a model.</b> This usually takes under a minute. The page updates by itself, and everyone is scored again with the new model when it finishes.</InfoNote>}
                {mm.in_use ? (
                  <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-[10rem_1fr]">
                    <dt className="text-slate-500">In use</dt><dd className="text-slate-900">Version {mm.in_use.version}, trained {ago(mm.in_use.finished_at)} ({fmtTime(mm.in_use.finished_at)})</dd>
                    <dt className="text-slate-500">Learned from</dt><dd className="text-slate-900">{fmtInt(mm.in_use.train_days)} user-days of {fmtInt(mm.in_use.users)} users, {fmtDay(mm.in_use.first_date)} to {fmtDay(mm.in_use.last_date)}</dd>
                    <dt className="text-slate-500">Started from</dt><dd className="text-slate-900">{mm.in_use.init === "federated" ? "The shared federated model, then fine-tuned on your data" : "Nothing: it learned from your data alone"}</dd>
                    <dt className="text-slate-500">Retrained</dt><dd className="text-slate-900">Automatically when it is over {mm.retrain_after_days} days old and newer data has arrived. You can also train it now.</dd>
                  </dl>
                ) : (
                  <div className="space-y-3">
                    <p className="text-sm text-slate-600">No model yet. Until there is one, risk comes from the drift score alone, which needs no training. A model is trained automatically after an upload once there is enough history:</p>
                    <Meter label="Scored user-days" have={e.have_user_days} need={e.need_user_days} />
                    <Meter label="Users" have={e.have_users} need={e.need_users} />
                    <Meter label="Days with scores" have={e.have_days} need={e.need_days} />
                  </div>
                )}
              </div>
            </Card>

            <Card>
              <CardHeader title="How much the model counts" subtitle="0% is the drift score alone, 100% is the model alone." />
              <div className="space-y-5 p-5">
                <div className="flex items-center justify-between gap-4">
                  <div><p className="text-sm font-medium text-slate-900">Use the model</p><p className="text-xs text-slate-500">Off means the drift score alone.</p></div>
                  <Toggle label="Use the model" checked={enabled} onChange={setEnabled} />
                </div>
                <div>
                  <label htmlFor="w" className="mb-2 block text-sm font-medium text-slate-900">Share of the model in the final risk: {weight}%</label>
                  <input id="w" type="range" min={0} max={100} step={5} value={weight} disabled={!enabled} onChange={(ev) => setWeight(Number(ev.target.value))} className="w-full accent-teal-600 disabled:opacity-50" />
                  <p className="mt-1 text-xs text-slate-500">The default is 70%: the model is usually the sharper of the two, and the drift score stays in as a check you can explain.</p>
                </div>
                {save.error && <InfoNote tone="red">{save.error}</InfoNote>}
              </div>
              <div className="flex justify-end border-t border-slate-100 px-5 py-3"><Button busy={save.busy} disabled={!dirty} onClick={apply}>Save model settings</Button></div>
            </Card>

            <Card>
              <CardHeader title="Train now" subtitle="Builds a new model from everything stored, then scores everyone again. Useful after uploading much more history." />
              <div className="space-y-3 p-5">
                {!e.enough && <InfoNote tone="amber">There is not enough history yet ({fmtInt(e.have_user_days)} of {fmtInt(e.need_user_days)} user-days, {fmtInt(e.have_users)} of {fmtInt(e.need_users)} users, {fmtInt(e.have_days)} of {fmtInt(e.need_days)} days). Training will stop and say so.</InfoNote>}
                {train.error && <InfoNote tone="red">{train.error}</InfoNote>}
                <Button variant="secondary" busy={train.busy || mm.training} disabled={!mm.torch_available} onClick={trainNow}>{mm.training ? "Training…" : "Train a new model"}</Button>
              </div>
            </Card>

            {mm.attempts.length > 0 && (
              <Card>
                <CardHeader title="Training history" />
                <TableWrap min={640}>
                  <thead><tr><th className={th}>Version</th><th className={th}>State</th><th className={th}>Started</th><th className={th}>How</th><th className={cn(th, "text-right")}>User-days</th><th className={th}>Note</th></tr></thead>
                  <tbody>{mm.attempts.map((a) => (
                    <tr key={a.version}>
                      <td className={cn(td, "font-medium text-slate-900")}>{a.version}</td>
                      <td className={td}><Badge tone={a.status === "ready" || a.status === "done" ? "green" : a.status === "failed" ? "red" : "blue"} dot>{a.status}</Badge></td>
                      <td className={cn(td, "whitespace-nowrap")}>{fmtTime(a.started_at)}</td>
                      <td className={td}>{a.trigger === "manual" ? "You asked" : "Automatic"}</td>
                      <td className={cn(td, "text-right tabular-nums")}>{a.train_days != null ? fmtInt(a.train_days) : ""}</td>
                      <td className={cn(td, "max-w-xs whitespace-normal text-xs")}>{a.note ?? ""}</td>
                    </tr>))}
                  </tbody>
                </TableWrap>
              </Card>
            )}
          </>
        );
      }}
    </Loaded>
  );
}

/* ---------------- Lock callback ---------------- */
function LockTab({ org, reload }: { org: Org; reload: () => void }) {
  const { refresh } = useOrg();
  const toast = useToast();
  const [url, setUrl] = useState(org.lock_callback_url ?? "");
  const act = useAction();
  const rot = useAction();
  const [shown, setShown] = useState<Shown | null>(null);
  const [confirm, setConfirm] = useState(false);

  async function save(remove = false) {
    const out = await act.run(() => api.patch<OrgUpdated>(`/orgs/${org.org_id}`, { lock_callback_url: remove ? "" : url.trim() }));
    if (!out) return;
    if (remove) { setUrl(""); setShown(null); }
    toast("success", remove ? "Lock switched off" : "Lock address saved", remove ? "The callback address was removed." : undefined);
    if (out.callback_secret) setShown({ title: "Callback secret. Shown once.", label: "Callback secret", value: out.callback_secret, extra: "Give it to the system that receives lock requests, so it can check they come from Drift Mining. It cannot be shown again." });
    reload(); refresh();
  }
  async function rotate() {
    const out = await rot.run(() => api.post<{ secret: string }>(`/orgs/${org.org_id}/callback-secret`));
    setConfirm(false);
    if (out) setShown({ title: "New callback secret. Shown once.", label: "Callback secret", value: out.secret, extra: "The old secret no longer works. Update the receiving system now." });
  }
  return (
    <div className="space-y-6">
      <InfoNote tone="teal" icon={Lock}>
        <b>Drift Mining never locks an account itself.</b> When you choose Lock on an alert, it sends a signed request to the address below, in your own system. Your system decides what to do. Every request is recorded in the audit log.
      </InfoNote>
      <Card>
        <CardHeader title="Lock callback" subtitle="The address in your own system that receives lock requests." action={org.lock_callback_url ? <Badge tone="green" dot>Connected</Badge> : <Badge tone="amber" dot>Not set up</Badge>} />
        <div className="space-y-4 p-5">
          <Field label="Callback address" hint="Starts with https://. Leave empty to switch Lock off. (For a trial on this computer, http://127.0.0.1 also works.)">
            <Input type="url" inputMode="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://your-system.example/drift-lock" />
          </Field>
          {shown && (
            <InfoNote tone="amber" icon={KeyRound}>
              <b>{shown.title}</b>
              <div className="my-2"><Secret value={shown.value} label={shown.label} /></div>
              {shown.extra}
            </InfoNote>
          )}
          {act.error && <InfoNote tone="red">{act.error}</InfoNote>}
          {rot.error && <InfoNote tone="red">{rot.error}</InfoNote>}
        </div>
        <div className="flex flex-wrap justify-end gap-2 border-t border-slate-100 px-5 py-3">
          {org.has_callback_secret && <Button variant="secondary" onClick={() => setConfirm(true)}>Replace secret</Button>}
          {org.lock_callback_url && <Button variant="secondary" busy={act.busy} onClick={() => save(true)}>Remove address</Button>}
          <Button busy={act.busy} disabled={url.trim() === (org.lock_callback_url ?? "") || url.trim() === ""} onClick={() => save()}>Save address</Button>
        </div>
      </Card>
      <Card>
        <CardHeader title="How the request is signed" subtitle="So your system can tell it really came from Drift Mining." />
        <div className="space-y-3 p-5 text-sm text-slate-600">
          <p>Each lock request is a <code className="rounded bg-slate-100 px-1 font-mono text-xs">POST</code> with the user and alert in the body, a timestamp header and a signature header made with your callback secret. Your system recomputes the signature and refuses anything that does not match.</p>
          <p>To try it without building anything, run the sample receiver on a computer with the project:</p>
          <pre className="overflow-x-auto rounded-lg bg-slate-900 p-3 font-mono text-xs text-slate-100">python scripts/phase7/lock_receiver.py</pre>
          <p>It listens on <code className="rounded bg-slate-100 px-1 font-mono text-xs">http://127.0.0.1:9100/lock</code>, asks for the secret, and prints whether each request's signature is valid. It never locks anything.</p>
        </div>
      </Card>
      <Modal open={confirm} onClose={() => setConfirm(false)} size="sm" tone="amber" icon={KeyRound} title="Replace the callback secret?" subtitle="The old secret stops working at once, so update your receiving system straight after."
        footer={<><Button variant="secondary" onClick={() => setConfirm(false)}>Cancel</Button><Button busy={rot.busy} onClick={rotate}>Replace secret</Button></>}>
        <p className="text-sm text-slate-600">The new secret is shown once. Copy it before you leave the page.</p>
      </Modal>
    </div>
  );
}

/* ---------------- Data access ---------------- */
function AccessTab({ org }: { org: Org }) {
  const act = useAction();
  const [shown, setShown] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  async function rotate() {
    const out = await act.run(() => api.post<{ api_key: string }>(`/orgs/${org.org_id}/api-key`));
    setConfirm(false);
    if (out) setShown(out.api_key);
  }
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Two ways to get activity in" subtitle="Both end in the same place: the activity is scored and alerts appear." />
        <div className="grid gap-4 p-5 sm:grid-cols-2">
          <div className="rounded-lg border border-slate-200 p-4">
            <p className="text-sm font-semibold text-slate-900">Upload a file</p>
            <p className="mt-1 text-sm text-slate-600">Export your activity log from your own system as a CSV and upload it on the Data Sources page. This is the usual way and needs no key.</p>
          </div>
          <div className="rounded-lg border border-slate-200 p-4">
            <p className="text-sm font-semibold text-slate-900">Send it from your own script</p>
            <p className="mt-1 text-sm text-slate-600">A script can post events straight to Drift Mining with the API key below, in the <code className="rounded bg-slate-100 px-1 font-mono text-xs">X-API-Key</code> header.</p>
          </div>
        </div>
      </Card>
      <Card>
        <CardHeader title="API key" subtitle="Only needed for the second way." />
        <div className="space-y-4 p-5">
          <p className="text-sm text-slate-600">The key is not stored anywhere readable, so it can only be replaced, never shown again. Replacing it stops any script using the old key.</p>
          {shown && <InfoNote tone="amber" icon={KeyRound}><b>New API key. Shown once.</b><div className="my-2"><Secret value={shown} label="API key" /></div>Use it in the X-API-Key header of your own scripts. The old key no longer works.</InfoNote>}
          {act.error && <InfoNote tone="red">{act.error}</InfoNote>}
        </div>
        <div className="flex justify-end border-t border-slate-100 px-5 py-3"><Button variant="secondary" onClick={() => setConfirm(true)}>Replace API key</Button></div>
      </Card>
      <Modal open={confirm} onClose={() => setConfirm(false)} size="sm" tone="amber" icon={KeyRound} title="Replace the API key?" subtitle="Any script using the old key stops working immediately."
        footer={<><Button variant="secondary" onClick={() => setConfirm(false)}>Cancel</Button><Button busy={act.busy} onClick={rotate}>Replace key</Button></>}>
        <p className="text-sm text-slate-600">The new key is shown once. Copy it before you leave the page.</p>
      </Modal>
    </div>
  );
}

/* ---------------- Privacy ---------------- */
function Privacy() {
  const rows: { t: string; b: string }[] = [
    { t: "Activity metadata only", b: "Drift Mining reads who did what, when, from which device and address, and whether it worked. It never reads the content of documents, messages or files." },
    { t: "What is stored", b: "The events you upload (user, time, kind of action, outcome, device, address), each person's daily numbers and risk, alerts, the decisions admins made, and an audit log of actions." },
    { t: "Names and e-mails", b: "Only an id is needed. If your file has names or e-mails you can leave those columns out. They are ignored if they are not mapped." },
    { t: "Upload history", b: "Keeps counts, grouped reasons without values, and row numbers of refused rows. It never keeps the refused values themselves." },
    { t: "The model", b: "Is trained on this organisation's data only, on the server, and is not shared. When federated learning is used, only model weights ever leave an organisation, never activity." },
    { t: "Who can see it", b: "Admins of this organisation. The platform owner sees counts (users, events, last upload), not individual activity." },
  ];
  return (
    <Card>
      <CardHeader title="Privacy" subtitle="What Drift Mining reads, keeps and shares." icon={ShieldCheck} />
      <ul className="divide-y divide-slate-100">
        {rows.map((r) => <li key={r.t} className="px-5 py-4"><p className="text-sm font-semibold text-slate-900">{r.t}</p><p className="mt-1 text-sm text-slate-600">{r.b}</p></li>)}
      </ul>
    </Card>
  );
}

/* ---------------- Security ---------------- */
function Security() {
  const { me } = useSession();
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Your password" subtitle={`Signed in as ${me?.email ?? ""}.`} icon={KeyRound} />
        <div className="p-5"><ChangePassword /></div>
      </Card>
      <InfoNote tone="slate">Administrators are managed by the platform owner. To add or disable an administrator, or if you forget your password, ask the platform owner.</InfoNote>
    </div>
  );
}
