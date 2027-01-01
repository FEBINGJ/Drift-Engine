import { useMemo, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowLeft, ArrowRight, Check, KeyRound, RefreshCw } from "lucide-react";
import { api } from "@/lib/api.ts";
import type { AdminRow, OrgCreated } from "@/lib/types.ts";
import { cn } from "@/lib/cn.ts";
import { BackLink, Button, Card, Field, InfoNote, Input, PageHeader, Progress, Secret, Select, useAction } from "@/components/ui.tsx";
import { useToast } from "@/context.tsx";

const STEPS = ["Organisation details", "First administrator", "Access", "Hand over"];
const ID_RE = /^[a-z0-9][a-z0-9_-]{1,39}$/;
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

/** A random first password the owner can pass on. It avoids look-alike characters. */
function makePassword(): string {
  const alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  const bytes = new Uint32Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => alphabet[b % alphabet.length]).join("");
}

function timeZones(): string[] {
  try { return (Intl as unknown as { supportedValuesOf: (k: string) => string[] }).supportedValuesOf("timeZone"); } catch { return ["UTC", "Asia/Kolkata"]; }
}

export function NewOrganisation() {
  const nav = useNavigate();
  const toast = useToast();
  const zones = useMemo(timeZones, []);
  const [step, setStep] = useState(1);

  const [orgId, setOrgId] = useState("");
  const [name, setName] = useState("");
  const [profile, setProfile] = useState<"workspace" | "cert">("workspace");
  const [tz, setTz] = useState("Asia/Kolkata");
  const [level, setLevel] = useState<"low" | "medium" | "high">("medium");
  const [made, setMade] = useState<OrgCreated | null>(null);

  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [adminMade, setAdminMade] = useState<AdminRow | null>(null);
  const [copied, setCopied] = useState(false);

  const create = useAction();
  const addAdmin = useAction();

  const idClean = orgId.trim().toLowerCase();
  const idError = orgId !== "" && !ID_RE.test(idClean) ? "Use 2 to 40 characters: lowercase letters, digits, - or _, starting with a letter or digit." : undefined;
  const step1Ok = ID_RE.test(idClean) && name.trim() !== "";
  const emailError = email !== "" && !EMAIL_RE.test(email.trim()) ? "That does not look like an e-mail address." : undefined;
  const step2Ok = EMAIL_RE.test(email.trim()) && pw.length >= 10;

  async function submitOrg(e: FormEvent) {
    e.preventDefault();
    if (!step1Ok) return;
    const out = await create.run(() => api.post<OrgCreated>("/orgs", { org_id: idClean, name: name.trim(), profile, timezone: tz.trim() || "UTC", sensitivity: level }));
    if (out) { setMade(out); setStep(2); }
  }
  async function submitAdmin(e: FormEvent) {
    e.preventDefault();
    if (!made || !step2Ok) return;
    const out = await addAdmin.run(() => api.post<AdminRow>(`/orgs/${made.org_id}/admins`, { email: email.trim(), password: pw }));
    if (out) { setAdminMade(out); setStep(3); toast("success", "Administrator created", `${out.email} can now sign in.`); }
  }

  return (
    <>
      <BackLink to="/organisations">Back to organisations</BackLink>
      <PageHeader title="New organisation" subtitle="Four short steps: details, the first administrator, access, and a checklist for handing over." />

      <Card className="mb-6 p-5">
        <div className="mb-3 flex items-center justify-between text-sm">
          <span className="font-medium text-slate-900">Step {step} of {STEPS.length}</span>
          <span className="text-slate-500">{Math.round(((step - 1) / STEPS.length) * 100 + (step === 4 ? 25 : 0))}% complete</span>
        </div>
        <Progress value={((step - 1) / STEPS.length) * 100 + (step === 4 ? 25 : 0)} />
        <ol className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {STEPS.map((s, i) => {
            const n = i + 1;
            const done = n < step || step === 4;
            return (
              <li key={s} className="flex items-center gap-2.5" aria-current={n === step ? "step" : undefined}>
                <span className={cn("flex h-8 w-8 shrink-0 items-center justify-center rounded-full border text-xs font-semibold",
                  done ? "border-teal-600 bg-teal-600 text-white" : n === step ? "border-teal-600 bg-white text-teal-700" : "border-slate-200 bg-white text-slate-400")}>
                  {done ? <Check className="h-4 w-4" /> : n}
                </span>
                <span className={cn("text-sm", n === step ? "font-medium text-slate-900" : "text-slate-500")}>{s}</span>
              </li>
            );
          })}
        </ol>
      </Card>

      {step === 1 && (
        <Card className="p-5 sm:p-6">
          <form onSubmit={submitOrg} className="space-y-5">
            <div><h2 className="text-base font-semibold text-slate-900">Organisation details</h2><p className="mt-0.5 text-sm text-slate-500">These can be changed later, except the short id.</p></div>
            {create.error && <InfoNote tone="red">{create.error}</InfoNote>}
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Short id" required error={idError} hint="Lowercase letters, digits, - or _. It cannot be changed later.">
                <Input value={orgId} onChange={(e) => setOrgId(e.target.value)} placeholder="acme-college" invalid={!!idError} autoFocus />
              </Field>
              <Field label="Name" required><Input value={name} maxLength={200} onChange={(e) => setName(e.target.value)} placeholder="Acme College" /></Field>
              <Field label="Kind of activity data" hint="Workspace-style: documents, mail and app sign-ins. CERT-style: logons, devices, files and web use.">
                <Select value={profile} onChange={(e) => setProfile(e.target.value as "workspace" | "cert")}>
                  <option value="workspace">Workspace-style</option><option value="cert">CERT-style</option>
                </Select>
              </Field>
              <Field label="Time zone" hint="Used to decide what counts as a night or a weekend for this organisation.">
                <Input value={tz} onChange={(e) => setTz(e.target.value)} list="owner-zones" autoComplete="off" />
                <datalist id="owner-zones">{zones.map((z) => <option key={z} value={z} />)}</datalist>
              </Field>
              <Field label="Alert level" hint="How many alerts to raise. The administrator can change it later.">
                <Select value={level} onChange={(e) => setLevel(e.target.value as "low" | "medium" | "high")}>
                  <option value="low">Low (fewer alerts)</option><option value="medium">Medium</option><option value="high">High (more alerts)</option>
                </Select>
              </Field>
            </div>
            <InfoNote tone="slate">Pressing Continue creates the organisation right away. Its API key is shown in step 3.</InfoNote>
            <div className="flex justify-between border-t border-slate-100 pt-4">
              <Button type="button" variant="secondary" icon={ArrowLeft} onClick={() => nav("/organisations")}>Cancel</Button>
              <Button busy={create.busy} disabled={!step1Ok}>Create and continue<ArrowRight className="h-4 w-4" /></Button>
            </div>
          </form>
        </Card>
      )}

      {step === 2 && made && (
        <Card className="p-5 sm:p-6">
          <form onSubmit={submitAdmin} className="space-y-5">
            <div><h2 className="text-base font-semibold text-slate-900">First administrator for {made.name}</h2><p className="mt-0.5 text-sm text-slate-500">They sign in with this e-mail and password, and should change the password after signing in.</p></div>
            <InfoNote tone="green">{made.name} was created. If you leave now you can add the administrator later from its page.</InfoNote>
            {addAdmin.error && <InfoNote tone="red">{addAdmin.error}</InfoNote>}
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="E-mail" required error={emailError}><Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="registrar@acme.example" invalid={!!emailError} autoFocus /></Field>
              <Field label="First password" required hint="At least 10 characters, not one character repeated, not the e-mail address.">
                <div className="flex gap-2">
                  <Input type="text" autoComplete="off" value={pw} onChange={(e) => setPw(e.target.value)} className="font-mono" />
                  <Button type="button" variant="secondary" icon={RefreshCw} onClick={() => setPw(makePassword())} aria-label="Make a password">Make one</Button>
                </div>
              </Field>
            </div>
            <div className="flex justify-between border-t border-slate-100 pt-4">
              <Button type="button" variant="ghost" onClick={() => setStep(3)}>Skip for now</Button>
              <Button busy={addAdmin.busy} disabled={!step2Ok}>Add administrator<ArrowRight className="h-4 w-4" /></Button>
            </div>
          </form>
        </Card>
      )}

      {step === 3 && made && (
        <Card className="space-y-5 p-5 sm:p-6">
          <div><h2 className="text-base font-semibold text-slate-900">Access</h2><p className="mt-0.5 text-sm text-slate-500">How {made.name} sends activity to Drift Mining.</p></div>
          <div className="rounded-xl border border-amber-200 bg-amber-50/50 p-4">
            <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-slate-900"><KeyRound className="h-4 w-4 text-amber-600" />API key (shown only once)</div>
            <Secret value={made.api_key} label="API key" />
            <p className="mt-2 text-xs text-slate-600">Copy it now. It is stored only as a one-way hash, so it cannot be shown again. If it is lost, replace it from the organisation page.</p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="rounded-xl border border-slate-200 p-4">
              <p className="text-sm font-semibold text-slate-900">Most organisations: upload a file</p>
              <p className="mt-1 text-sm text-slate-600">The administrator exports their activity log as a CSV and uploads it in the dashboard under Data Sources. No key is needed for that.</p>
            </div>
            <div className="rounded-xl border border-slate-200 p-4">
              <p className="text-sm font-semibold text-slate-900">Optional: send from their own system</p>
              <p className="mt-1 text-sm text-slate-600">Their scripts can post events to the server with this key. Pass it on privately, never by e-mail to a group.</p>
            </div>
          </div>
          <label className="flex items-start gap-2.5 text-sm text-slate-700">
            <input type="checkbox" checked={copied} onChange={(e) => setCopied(e.target.checked)} className="mt-0.5 h-4 w-4 rounded border-slate-300 text-teal-600 focus:ring-teal-500" />
            I have copied the API key, or I will not need it.
          </label>
          <div className="flex justify-end border-t border-slate-100 pt-4"><Button disabled={!copied} onClick={() => setStep(4)}>Continue<ArrowRight className="h-4 w-4" /></Button></div>
        </Card>
      )}

      {step === 4 && made && (
        <Card className="space-y-5 p-5 sm:p-6">
          <div><h2 className="text-base font-semibold text-slate-900">Hand over to {adminMade ? adminMade.email : "the administrator"}</h2><p className="mt-0.5 text-sm text-slate-500">What happens next, on their side.</p></div>
          {!adminMade && <InfoNote tone="amber">No administrator was added yet. Nobody can sign in to {made.name} until you add one from its page.</InfoNote>}
          <ol className="space-y-3">
            {[
              ["Sign in", adminMade ? `With ${adminMade.email} and the first password you set. They should change it under Settings.` : "After you add an administrator."],
              ["Upload the first export", "Data Sources, then Upload. Several weeks of history is best, because Drift Mining learns what is normal for each person first."],
              ["Review the alerts", "Each alert can be marked Safe, Suspicious or Lock."],
              ["Set the Lock address", "In Settings, the address of their own system. Until then Lock stays switched off, and nothing is ever locked by Drift Mining itself."],
            ].map(([t, b], i) => (
              <li key={t} className="flex gap-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-teal-50 text-xs font-semibold text-teal-700">{i + 1}</span>
                <span className="text-sm"><b className="text-slate-900">{t}.</b> <span className="text-slate-600">{b}</span></span>
              </li>
            ))}
          </ol>
          <div className="flex flex-wrap justify-end gap-2 border-t border-slate-100 pt-4">
            <Button variant="secondary" onClick={() => nav("/organisations")}>All organisations</Button>
            <Button onClick={() => nav(`/organisations/${encodeURIComponent(made.org_id)}`)}>Open {made.name}<ArrowRight className="h-4 w-4" /></Button>
          </div>
        </Card>
      )}
    </>
  );
}
