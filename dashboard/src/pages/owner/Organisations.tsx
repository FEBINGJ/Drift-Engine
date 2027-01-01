import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Building2, Plus, Search } from "lucide-react";
import { api } from "@/lib/api.ts";
import { ago, fmtInt } from "@/lib/format.ts";
import type { Org } from "@/lib/types.ts";
import { Badge, Card, EmptyState, Input, Loaded, LinkButton, PageHeader, Segmented, TableWrap, td, th, useLoad } from "@/components/ui.tsx";

export function profileLabel(p: string): string {
  return p === "cert" ? "CERT-style" : p === "workspace" ? "Workspace-style" : p;
}

/** The table of organisations, used on the platform overview and on the organisations page. */
export function OrgRows({ orgs }: { orgs: Org[] }) {
  return (
    <TableWrap min={660}>
      <thead>
        <tr>
          <th className={th}>Organisation</th><th className={th}>Kind of data</th>
          <th className={`${th} text-right`}>Users</th><th className={`${th} text-right`}>Events</th>
          <th className={th}>Last upload</th><th className={th}>Status</th>
        </tr>
      </thead>
      <tbody>
        {orgs.map((o) => (
          <tr key={o.org_id} className="hover:bg-slate-50/70">
            <td className={td}>
              <Link to={`/organisations/${encodeURIComponent(o.org_id)}`} className="font-medium text-slate-900 hover:text-teal-700 focus:outline-none focus-visible:underline">{o.name}</Link>
              <div className="font-mono text-xs text-slate-500">{o.org_id}</div>
            </td>
            <td className={td}><Badge tone={o.profile === "cert" ? "indigo" : "teal"}>{profileLabel(o.profile)}</Badge></td>
            <td className={`${td} text-right tabular-nums`}>{fmtInt(o.users)}</td>
            <td className={`${td} text-right tabular-nums`}>{fmtInt(o.events)}</td>
            <td className={`${td} whitespace-nowrap text-slate-500`}>{o.last_ingest_at ? ago(o.last_ingest_at) : "nothing yet"}</td>
            <td className={td}><Badge tone={o.is_active ? "green" : "grey"} dot>{o.is_active ? "Active" : "Disabled"}</Badge></td>
          </tr>
        ))}
      </tbody>
    </TableWrap>
  );
}

export function Organisations() {
  const state = useLoad(() => api.get<Org[]>("/orgs"), []);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<"all" | "active" | "disabled">("all");

  return (
    <>
      <PageHeader
        title="Organisations"
        subtitle="Each organisation sees only its own data. You see counts and settings, never anyone's activity."
        actions={<LinkButton to="/organisations/new" variant="primary" icon={Plus}>New organisation</LinkButton>}
      />
      <Loaded state={state}>
        {(orgs) => <List orgs={orgs} q={q} setQ={setQ} status={status} setStatus={setStatus} />}
      </Loaded>
    </>
  );
}

function List({ orgs, q, setQ, status, setStatus }: { orgs: Org[]; q: string; setQ: (s: string) => void; status: "all" | "active" | "disabled"; setStatus: (s: "all" | "active" | "disabled") => void }) {
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return orgs.filter((o) =>
      (status === "all" || (status === "active") === o.is_active) &&
      (needle === "" || o.name.toLowerCase().includes(needle) || o.org_id.includes(needle)));
  }, [orgs, q, status]);

  if (orgs.length === 0) {
    return (
      <Card>
        <EmptyState icon={Building2} title="No organisations yet" body="Create the first organisation, give its administrator a login, and they can upload their first activity export."
          action={<LinkButton to="/organisations/new" variant="primary" icon={Plus}>Create the first organisation</LinkButton>} />
      </Card>
    );
  }
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
        <div className="relative w-full max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by name or id…" aria-label="Search organisations" className="pl-9" />
        </div>
        <Segmented value={status} onChange={setStatus} options={[{ id: "all", label: "All" }, { id: "active", label: "Active" }, { id: "disabled", label: "Disabled" }]} />
      </div>
      {shown.length === 0
        ? <EmptyState title="No organisation matches" body="Try a different name, or switch the status filter back to All." />
        : <OrgRows orgs={shown} />}
      <p className="border-t border-slate-100 px-4 py-3 text-xs text-slate-500">{shown.length} of {orgs.length} organisation{orgs.length === 1 ? "" : "s"}</p>
    </Card>
  );
}
