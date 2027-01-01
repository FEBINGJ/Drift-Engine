import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, Download, FileSpreadsheet, KeyRound, TriangleAlert, Upload as UploadIcon, Users as UsersIcon } from "lucide-react";
import { useOrg } from "@/context.tsx";
import { api } from "@/lib/api.ts";
import { fmtBytes, fmtInt, fmtTime, ago } from "@/lib/format.ts";
import type { Page, Templates, Upload } from "@/lib/types.ts";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorState, InfoNote, LinkButton, PageHeader, PageSkeleton, Pagination, TableWrap, td, th, useAction, useLoad, type Tone } from "@/components/ui.tsx";

const SIZE = 10;
const busy = (u: Upload) => ["queued", "processing"].includes(u.status) || ["queued", "running"].includes(u.scoring_status);

const STATE: Record<string, { label: string; tone: Tone }> = {
  queued: { label: "Waiting", tone: "blue" }, processing: { label: "Saving", tone: "blue" }, completed: { label: "Saved", tone: "green" },
  done: { label: "Saved", tone: "green" }, failed: { label: "Failed", tone: "red" }, interrupted: { label: "Interrupted", tone: "amber" },
};
const SCORING: Record<string, { label: string; tone: Tone }> = {
  queued: { label: "Waiting", tone: "blue" }, running: { label: "Scoring", tone: "blue" }, completed: { label: "Scored", tone: "green" },
  done: { label: "Scored", tone: "green" }, failed: { label: "Failed", tone: "red" }, error: { label: "Failed", tone: "red" }, none: { label: "Skipped", tone: "grey" }, skipped: { label: "Skipped", tone: "grey" },
};

export function DataSources() {
  const { overview: o } = useOrg();
  const [page, setPage] = useState(1);
  const list = useLoad(() => api.get<Page<Upload>>("/uploads", { limit: SIZE, offset: (page - 1) * SIZE }), [page]);
  const tpl = useLoad(() => api.get<Templates>("/templates"), []);
  const working = list.data?.items.some(busy);
  const { reload } = list;
  useEffect(() => { if (!working) return; const t = setInterval(reload, 2000); return () => clearInterval(t); }, [working, reload]);
  if (!o) return <PageSkeleton />;
  const last = list.data?.items.find((u) => u.kind !== "users");

  return (
    <>
      <PageHeader title="Data sources" subtitle="Where Drift Mining gets activity from. It saves who did what and when, never the content itself." actions={<LinkButton to="/data-sources/upload" variant="primary" icon={UploadIcon}>Upload activity</LinkButton>} />

      <div className="mb-6 grid gap-4 lg:grid-cols-2">
        <Card className="flex flex-col p-5">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-teal-50 text-teal-600"><FileSpreadsheet className="h-5 w-5" /></div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2"><h2 className="text-base font-semibold text-slate-900">CSV upload</h2><Badge tone={o.events_total > 0 ? "green" : "grey"} dot>{o.events_total > 0 ? "In use" : "Not used yet"}</Badge></div>
              <p className="mt-1 text-sm text-slate-600">Export your activity log, drop it here, check the columns, and everyone is scored. Works with any system that can export CSV.</p>
              <p className="mt-2 text-xs text-slate-500">{o.events_total > 0 ? `${fmtInt(o.events_total)} events from ${fmtInt(o.users)} users. Last upload ${ago(o.last_ingest_at)}.` : "Nothing uploaded yet."}</p>
            </div>
          </div>
          <div className="mt-4 flex flex-wrap gap-2 pt-1"><LinkButton to="/data-sources/upload" variant="primary">Upload activity</LinkButton>
            {tpl.data && Object.entries(tpl.data.samples).filter(([k]) => k !== "users").map(([k, s]) => (
              <Button key={k} variant="secondary" icon={Download} title={s.description} onClick={() => void api.download(s.url, `${k}-sample.csv`)}>{k === "workspace" ? "Workspace-style sample" : k === "cert" ? "CERT-style sample" : `${k} sample`}</Button>
            ))}
          </div>
        </Card>

        <Card className="flex flex-col p-5">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600"><KeyRound className="h-5 w-5" /></div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2"><h2 className="text-base font-semibold text-slate-900">Send automatically</h2><Badge tone="grey">Optional</Badge></div>
              <p className="mt-1 text-sm text-slate-600">If your own scripts should send events every day, they authenticate with an API key instead of uploading a file.</p>
              <p className="mt-2 text-xs text-slate-500">The key is shown once, so if it was lost, replace it under <Link to="/settings?tab=access" className="font-medium text-teal-700 hover:underline">Settings, Data access</Link>. Uploading a file never needs a key.</p>
            </div>
          </div>
        </Card>
      </div>

      <Card className="mb-6">
        <CardHeader title="Upload history" subtitle={working ? "Something is being processed. This list updates by itself." : undefined} />
        {list.error && !list.data ? <ErrorState message={list.error} onRetry={list.reload} /> : !list.data ? <div className="p-6"><PageSkeleton /></div> : list.data.items.length === 0 ? (
          <EmptyState icon={UploadIcon} title="No uploads yet" body="Start with a small file to see how it works. A sample file with invented data is above." action={<LinkButton to="/data-sources/upload" variant="primary">Upload activity</LinkButton>} />
        ) : (
          <>
            <TableWrap min={860}>
              <thead><tr><th className={th}>File</th><th className={th}>When</th><th className={th}>State</th><th className={`${th} text-right`}>Saved</th><th className={`${th} text-right`}>Repeats</th><th className={`${th} text-right`}>Refused</th><th className={th}>Scoring</th></tr></thead>
              <tbody>
                {list.data.items.map((u) => {
                  const s = STATE[u.status] ?? { label: u.status, tone: "grey" as Tone };
                  const sc = SCORING[u.scoring_status] ?? { label: u.scoring_status, tone: "grey" as Tone };
                  return (
                    <tr key={u.id}>
                      <td className={td}><p className="font-medium text-slate-900">{u.filename || `Upload ${u.id}`}</p><p className="text-xs text-slate-500">{u.kind === "users" ? "Users file" : "Activity file"} · {fmtBytes(u.bytes)}{u.source === "api" ? " · sent by API key" : ""}</p></td>
                      <td className={`${td} whitespace-nowrap`}>{fmtTime(u.created_at)}</td>
                      <td className={td}><Badge tone={s.tone}>{s.label}</Badge>{u.note && <p className="mt-1 max-w-64 text-xs text-slate-500">{u.note}</p>}</td>
                      <td className={`${td} text-right tabular-nums`}>{fmtInt(u.accepted)}</td>
                      <td className={`${td} text-right tabular-nums`}>{fmtInt(u.duplicates)}</td>
                      <td className={`${td} text-right tabular-nums`}>{u.rejected ? <><span className="text-amber-600">{fmtInt(u.rejected)}</span>{u.stored_rejections > 0 && <button className="mt-0.5 block w-full text-right text-xs font-medium text-teal-700 hover:underline" onClick={() => void api.download(`/uploads/${u.id}/rejected.csv`, `upload-${u.id}-refused.csv`)}>Download list</button>}</> : <span className="text-slate-400">0</span>}</td>
                      <td className={td}>{u.kind === "users" ? <span className="text-slate-400">Not needed</span> : <Badge tone={sc.tone}>{sc.label}</Badge>}</td>
                    </tr>
                  );
                })}
              </tbody>
            </TableWrap>
            <Pagination page={page} pageSize={SIZE} total={list.data.total} onPage={setPage} />
          </>
        )}
      </Card>

      {last && last.scoring_status === "done" && o.open_alerts > 0 && (
        <InfoNote tone="teal" icon={CheckCircle2} className="mb-6"><b>{o.open_alerts} {o.open_alerts === 1 ? "alert is" : "alerts are"} waiting.</b> <Link to="/alerts?status=open" className="font-medium underline">Review them</Link></InfoNote>
      )}

      <UsersFile onDone={list.reload} />
    </>
  );
}

function UsersFile({ onDone }: { onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const act = useAction();
  const [name, setName] = useState("");
  const [result, setResult] = useState<Upload | null>(null);
  async function send() {
    const f = input.current?.files?.[0];
    if (!f) return;
    const fd = new FormData(); fd.append("file", f);
    const out = await act.run(() => api.upload<Upload>("/uploads/users", fd));
    if (out) { setResult(out); setName(""); if (input.current) input.current.value = ""; onDone(); }
  }
  return (
    <Card>
      <CardHeader icon={UsersIcon} title="Users file" subtitle="Optional. Adds each person's department, role and peer group so people are compared with similar colleagues." />
      <div className="space-y-3 px-5 pb-5">
        <p className="text-xs text-slate-500">Columns: user_id, role, department, group, email. The e-mail is optional and only helps you see whom to lock.</p>
        {act.error && <InfoNote tone="red" icon={TriangleAlert}>{act.error}</InfoNote>}
        {result && <InfoNote tone="green" icon={CheckCircle2}><b>Users saved.</b> {fmtInt(Number((result.summary as { created?: number }).created ?? result.accepted))} created or updated. Refused rows: {result.rejected}.</InfoNote>}
        <div className="flex flex-wrap items-center gap-3">
          <input id="users-file" ref={input} type="file" accept=".csv,text/csv" className="sr-only" onChange={(e) => setName(e.target.files?.[0]?.name ?? "")} />
          <Button variant="secondary" icon={FileSpreadsheet} onClick={() => input.current?.click()}>{name || "Choose a CSV file"}</Button>
          <Button onClick={send} disabled={!name} busy={act.busy}>Upload users</Button>
          {tplLink()}
        </div>
      </div>
    </Card>
  );
}
function tplLink() {
  return <button className="text-xs font-medium text-teal-700 hover:underline" onClick={() => void api.download("/templates/users.csv", "users-sample.csv")}>Download a sample users file</button>;
}
