import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { Ban, CheckCircle2, KeyRound, Plus, UserCog } from "lucide-react";
import { api } from "@/lib/api.ts";
import { ago, fmtInt, fmtTime } from "@/lib/format.ts";
import type { AdminRow, Org, OrgUpdated } from "@/lib/types.ts";
import { Badge, BackLink, Button, Card, CardHeader, EmptyState, Field, InfoNote, Input, KpiCard, Loaded, Modal, PageHeader, Secret, TableWrap, td, th, useAction, useLoad } from "@/components/ui.tsx";
import { useToast } from "@/context.tsx";
import { Building2, Database, Users } from "lucide-react";

export function OrgDetail() {
  const { orgId = "" } = useParams();
  const org = useLoad(() => api.get<Org>(`/orgs/${orgId}`), [orgId]);
  const admins = useLoad(() => api.get<AdminRow[]>(`/orgs/${orgId}/admins`), [orgId]);
  const toast = useToast();
  const [adding, setAdding] = useState(false);
  const [pwFor, setPwFor] = useState<AdminRow | null>(null);
  const [confirmOrg, setConfirmOrg] = useState<Org | null>(null);
  const [confirmKey, setConfirmKey] = useState(false);
  const [newKey, setNewKey] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const add = useAction();
  const setPass = useAction();
  const toggle = useAction();
  const key = useAction();

  async function addAdmin(e: FormEvent) {
    e.preventDefault();
    const out = await add.run(() => api.post<AdminRow>(`/orgs/${orgId}/admins`, { email: email.trim(), password: pw }));
    if (out) { setAdding(false); setEmail(""); setPw(""); admins.reload(); toast("success", "Administrator added", out.email); }
  }
  async function savePassword(e: FormEvent) {
    e.preventDefault();
    if (!pwFor) return;
    const out = await setPass.run(() => api.patch<AdminRow>(`/admins/${pwFor.id}`, { new_password: pw }));
    if (out) { setPwFor(null); setPw(""); toast("success", "Password set", `${out.email} must use the new password now.`); }
  }
  async function setActive(a: AdminRow, active: boolean) {
    const out = await toggle.run(() => api.patch<AdminRow>(`/admins/${a.id}`, { is_active: active }));
    if (out) { admins.reload(); toast("success", active ? "Administrator enabled" : "Administrator disabled", a.email); }
  }
  async function setOrgActive(o: Org) {
    const out = await toggle.run(() => api.patch<OrgUpdated>(`/orgs/${o.org_id}`, { is_active: !o.is_active }));
    if (out) { setConfirmOrg(null); org.reload(); toast("success", o.is_active ? "Organisation disabled" : "Organisation enabled", o.name); }
  }
  async function rotateKey() {
    const out = await key.run(() => api.post<{ api_key: string }>(`/orgs/${orgId}/api-key`));
    if (out) { setConfirmKey(false); setNewKey(out.api_key); }
  }

  return (
    <>
      <BackLink to="/organisations">All organisations</BackLink>
      <Loaded state={org}>
        {(o) => (
          <>
            <PageHeader
              title={<span className="flex flex-wrap items-center gap-3">{o.name}{o.is_active ? <Badge tone="green" dot>Active</Badge> : <Badge tone="red" dot>Disabled</Badge>}</span>}
              subtitle={<span className="font-mono text-xs">{o.org_id}</span>}
              actions={<Button variant={o.is_active ? "secondary" : "success"} icon={o.is_active ? Ban : CheckCircle2} onClick={() => setConfirmOrg(o)}>{o.is_active ? "Disable organisation" : "Enable organisation"}</Button>}
            />
            <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
              <KpiCard icon={Users} label="Users monitored" value={fmtInt(o.users)} tone="indigo" />
              <KpiCard icon={Database} label="Events held" value={fmtInt(o.events)} tone="blue" />
              <KpiCard icon={Building2} label="Last upload" value={<span className="text-lg">{ago(o.last_ingest_at)}</span>} sub={fmtTime(o.last_ingest_at)} tone="teal" />
              <KpiCard icon={KeyRound} label="Lock address" value={<span className="text-lg">{o.lock_callback_url ? "Set" : "Not set"}</span>} sub={o.has_callback_secret ? "Signed with a secret" : "No secret yet"} tone={o.lock_callback_url ? "green" : "amber"} />
            </div>

            <div className="grid gap-6 lg:grid-cols-[1fr_1.4fr]">
              <div className="space-y-6">
                <Card>
                  <CardHeader title="Details" />
                  <dl className="grid grid-cols-2 gap-x-4 gap-y-4 px-5 py-4 text-sm">
                    {[["Kind of data", o.profile], ["Time zone", o.timezone], ["Alert level", `${o.sensitivity} (alerts from ${o.alert_threshold})`], ["Created", fmtTime(o.created_at)]].map(([k, v]) => (
                      <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd className="mt-0.5 font-medium capitalize text-slate-900">{v}</dd></div>
                    ))}
                  </dl>
                </Card>
                <Card>
                  <CardHeader title="API key" subtitle="For sending events from the organisation's own system" />
                  <div className="space-y-3 px-5 py-4">
                    {newKey ? <><InfoNote tone="amber">Copy this now. It is shown once and the old key stops working.</InfoNote><Secret value={newKey} label="New API key" /></>
                      : <p className="text-sm text-slate-600">The key is stored hashed, so it cannot be shown again. Replace it if it is lost.</p>}
                    <Button variant="secondary" icon={KeyRound} onClick={() => setConfirmKey(true)}>Replace API key</Button>
                  </div>
                </Card>
              </div>

              <Card>
                <CardHeader title="Administrators" subtitle="The people who sign in for this organisation" action={<Button size="sm" icon={Plus} onClick={() => { setPw(""); setEmail(""); add.clear(); setAdding(true); }}>Add administrator</Button>} />
                <Loaded state={admins}>
                  {(rows) => rows.length === 0 ? <EmptyState icon={UserCog} title="No administrators yet" body="Add one so someone can sign in and upload data." /> : (
                    <TableWrap min={560}>
                      <thead><tr><th className={th}>E-mail</th><th className={th}>Status</th><th className={th}>Last sign-in</th><th className={th} /></tr></thead>
                      <tbody>
                        {rows.map((a) => (
                          <tr key={a.id}>
                            <td className={td}><span className="font-medium text-slate-900">{a.email}</span></td>
                            <td className={td}>{a.is_active ? <Badge tone="green" dot>Active</Badge> : <Badge tone="red" dot>Disabled</Badge>}</td>
                            <td className={td}>{ago(a.last_login_at)}</td>
                            <td className={`${td} text-right`}>
                              <div className="flex justify-end gap-2">
                                <Button size="sm" variant="secondary" onClick={() => { setPw(""); setPass.clear(); setPwFor(a); }}>Set password</Button>
                                <Button size="sm" variant="ghost" onClick={() => void setActive(a, !a.is_active)}>{a.is_active ? "Disable" : "Enable"}</Button>
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </TableWrap>
                  )}
                </Loaded>
              </Card>
            </div>
            <p className="mt-6 text-xs text-slate-500">You see this organisation's settings and counts. Its activity, alerts and decisions are visible only to its own administrators. <Link to="/organisations" className="text-teal-700 hover:underline">Back to the list</Link>.</p>
          </>
        )}
      </Loaded>

      <Modal open={adding} onClose={() => setAdding(false)} title="Add administrator" subtitle="They can sign in straight away with this password." footer={<><Button variant="secondary" onClick={() => setAdding(false)}>Cancel</Button><Button busy={add.busy} form="add-admin" type="submit">Add administrator</Button></>}>
        <form id="add-admin" onSubmit={addAdmin} className="space-y-4">
          {add.error && <InfoNote tone="red">{add.error}</InfoNote>}
          <Field label="E-mail" required><Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoFocus /></Field>
          <Field label="Starting password" required hint="At least 10 characters. Tell them to change it after signing in."><Input type="text" required minLength={10} value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
        </form>
      </Modal>

      <Modal open={!!pwFor} onClose={() => setPwFor(null)} title="Set a new password" subtitle={pwFor?.email} footer={<><Button variant="secondary" onClick={() => setPwFor(null)}>Cancel</Button><Button busy={setPass.busy} form="set-pass" type="submit">Set password</Button></>}>
        <form id="set-pass" onSubmit={savePassword} className="space-y-4">
          {setPass.error && <InfoNote tone="red">{setPass.error}</InfoNote>}
          <Field label="New password" required hint="At least 10 characters. Their current login stops working."><Input type="text" required minLength={10} value={pw} onChange={(e) => setPw(e.target.value)} autoFocus /></Field>
        </form>
      </Modal>

      <Modal open={!!confirmOrg} onClose={() => setConfirmOrg(null)} size="sm" tone={confirmOrg?.is_active ? "red" : "green"} icon={confirmOrg?.is_active ? Ban : CheckCircle2}
        title={confirmOrg?.is_active ? "Disable this organisation?" : "Enable this organisation?"}
        subtitle={confirmOrg?.is_active ? "Nobody in it can sign in or send data until you enable it again. Nothing is deleted." : "Its administrators can sign in again."}
        footer={<><Button variant="secondary" onClick={() => setConfirmOrg(null)}>Cancel</Button><Button variant={confirmOrg?.is_active ? "danger" : "success"} busy={toggle.busy} onClick={() => confirmOrg && void setOrgActive(confirmOrg)}>{confirmOrg?.is_active ? "Disable" : "Enable"}</Button></>}>
        {toggle.error && <InfoNote tone="red">{toggle.error}</InfoNote>}
        <p className="text-sm text-slate-600">{confirmOrg?.name}</p>
      </Modal>

      <Modal open={confirmKey} onClose={() => setConfirmKey(false)} size="sm" tone="amber" icon={KeyRound} title="Replace the API key?" subtitle="The current key stops working at once. Anything sending events with it must be given the new one."
        footer={<><Button variant="secondary" onClick={() => setConfirmKey(false)}>Cancel</Button><Button variant="warning" busy={key.busy} onClick={() => void rotateKey()}>Replace key</Button></>}>
        {key.error && <InfoNote tone="red">{key.error}</InfoNote>}
      </Modal>
    </>
  );
}
