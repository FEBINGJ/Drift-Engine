import { useState } from "react";
import { History } from "lucide-react";
import { useSession } from "@/auth.tsx";
import { api } from "@/lib/api.ts";
import { actionLabel, fmtTime } from "@/lib/format.ts";
import type { AuditRow } from "@/lib/types.ts";
import { Badge, Card, EmptyState, Loaded, PageHeader, Pagination, Select, TableWrap, td, th, useLoad } from "@/components/ui.tsx";
import { cn } from "@/lib/cn.ts";

const PAGE = 25;
const OWNER_ACTIONS = ["login", "login_failed", "org_created", "org_updated", "admin_created", "admin_updated", "api_key_rotated", "password_changed"];
const ADMIN_ACTIONS = ["login", "login_failed", "alert_safe", "alert_suspicious", "alert_locked", "lock_failed", "upload_started", "org_updated", "model_settings_changed"];

function describe(r: AuditRow): string {
  const d = r.detail ?? {};
  const bits: string[] = [];
  if (r.target) bits.push(r.target);
  if (typeof d.filename === "string") bits.push(d.filename);
  if (typeof d.result === "string") bits.push(String(d.result));
  if (typeof d.enabled === "boolean") bits.push(d.enabled ? "model on" : "model off");
  if (typeof d.weight === "number") bits.push(`model share ${Math.round(d.weight * 100)}%`);
  if (Array.isArray(d.fields) && d.fields.length) bits.push(`changed: ${d.fields.map((f) => String(f).replace(/_/g, " ")).join(", ")}`);
  if (typeof d.note === "string" && d.note) bits.push(`“${d.note}”`);
  return bits.join(" · ");
}
const tone = (a: string) => (a.includes("failed") ? "red" : a.startsWith("alert_locked") ? "amber" : a.startsWith("alert_") ? "teal" : "grey") as "red" | "amber" | "teal" | "grey";

export function Activity() {
  const { me } = useSession();
  const owner = me?.role === "platform_owner";
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  // Ask for one extra row to know whether another page exists (the endpoint returns no total).
  const state = useLoad(() => api.get<AuditRow[]>("/audit", { limit: PAGE + 1, offset: (page - 1) * PAGE, action: action || undefined }), [page, action]);
  const options = owner ? OWNER_ACTIONS : ADMIN_ACTIONS;
  return (
    <>
      <PageHeader title="Audit logs" subtitle="Every sign-in, decision, upload and settings change, kept so you can show who did what and when." />
      <Card>
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-5 py-3">
          <label htmlFor="act" className="text-xs font-medium text-slate-500">Show</label>
          <Select id="act" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }} className="w-auto min-w-48">
            <option value="">All activity</option>
            {options.map((a) => <option key={a} value={a}>{actionLabel(a)}</option>)}
          </Select>
        </div>
        <Loaded state={state}>
          {(rows) => {
            const more = rows.length > PAGE;
            const shown = rows.slice(0, PAGE);
            if (!shown.length) return <EmptyState icon={History} title="Nothing here yet" body={action ? "No entries of this kind." : "Entries appear as people sign in and use the dashboard."} />;
            return (
              <>
                <TableWrap min={680}>
                  <thead><tr><th className={th}>When</th><th className={th}>What happened</th><th className={th}>Details</th></tr></thead>
                  <tbody>{shown.map((r) => (
                    <tr key={r.id}>
                      <td className={cn(td, "whitespace-nowrap text-xs")}>{fmtTime(r.at)}</td>
                      <td className={td}><Badge tone={tone(r.action)}>{actionLabel(r.action)}</Badge></td>
                      <td className={cn(td, "whitespace-normal break-words text-xs text-slate-600")}>{describe(r)}</td>
                    </tr>))}
                  </tbody>
                </TableWrap>
                <Pagination page={page} pageSize={PAGE} total={more ? page * PAGE + 1 : (page - 1) * PAGE + shown.length} onPage={setPage} />
              </>
            );
          }}
        </Loaded>
      </Card>
    </>
  );
}
