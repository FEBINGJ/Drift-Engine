import { Building2, CheckCircle2, Database, Plus, Users } from "lucide-react";
import { api } from "@/lib/api.ts";
import { fmtInt } from "@/lib/format.ts";
import type { Org } from "@/lib/types.ts";
import { Card, CardHeader, EmptyState, InfoNote, KpiCard, LinkButton, Loaded, PageHeader, useLoad } from "@/components/ui.tsx";
import { OrgRows } from "./Organisations.tsx";

const STEPS = [
  "Create the organisation and its first administrator.",
  "Give the administrator their login through a private channel.",
  "They upload an export of their activity log. Drift Mining learns a baseline for each person.",
  "Alerts appear for the administrator to mark Safe, Suspicious or Lock.",
];

export function PlatformOverview() {
  const state = useLoad(() => api.get<Org[]>("/orgs"), []);
  return (
    <>
      <PageHeader
        title="Platform overview"
        subtitle="Every organisation on this platform. You see counts and settings, never anyone's activity."
        actions={<LinkButton to="/organisations/new" variant="primary" icon={Plus}>Create organisation</LinkButton>}
      />
      <Loaded state={state}>
        {(orgs) => {
          const active = orgs.filter((o) => o.is_active).length;
          const users = orgs.reduce((s, o) => s + o.users, 0);
          const events = orgs.reduce((s, o) => s + o.events, 0);
          return (
            <div className="space-y-6">
              <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
                <KpiCard icon={Building2} label="Organisations" value={fmtInt(orgs.length)} sub={`${orgs.length - active} disabled`} to="/organisations" />
                <KpiCard icon={CheckCircle2} tone="green" label="Active organisations" value={fmtInt(active)} sub="Can sign in and upload" />
                <KpiCard icon={Users} tone="indigo" label="Users monitored" value={fmtInt(users)} sub="Across all organisations" />
                <KpiCard icon={Database} tone="blue" label="Events held" value={fmtInt(events)} sub="Activity records, no content" />
              </div>

              <div className="grid gap-6 xl:grid-cols-3">
                <Card className="lg:col-span-2">
                  <CardHeader title="Organisations" subtitle="Open one to manage its administrators, access and status."
                    action={<LinkButton to="/organisations" size="sm">See all</LinkButton>} />
                  {orgs.length === 0
                    ? <EmptyState icon={Building2} title="No organisations yet" body="Create the first one to get started."
                        action={<LinkButton to="/organisations/new" variant="primary" icon={Plus}>Create organisation</LinkButton>} />
                    : <OrgRows orgs={orgs} />}
                </Card>
                <Card>
                  <CardHeader title="How a new organisation gets started" />
                  <ol className="space-y-4 p-5 text-sm text-slate-600">
                    {STEPS.map((s, i) => (
                      <li key={s} className="flex gap-3">
                        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-teal-50 text-xs font-semibold text-teal-700">{i + 1}</span>
                        <span>{s}</span>
                      </li>
                    ))}
                  </ol>
                  <div className="px-5 pb-5"><InfoNote tone="teal">The new organisation wizard covers steps 1 and 2 and shows the API key once.</InfoNote></div>
                </Card>
              </div>
            </div>
          );
        }}
      </Loaded>
    </>
  );
}
