import { Download, FileSpreadsheet, ShieldCheck, Upload, Lock, Gauge } from "lucide-react";
import { useSession } from "@/auth.tsx";
import { api } from "@/lib/api.ts";
import type { Templates } from "@/lib/types.ts";
import { Button, Card, CardHeader, InfoNote, PageHeader, useAction, useLoad } from "@/components/ui.tsx";

function Step({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <li className="flex gap-4 px-5 py-4">
      <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-teal-600 text-xs font-semibold text-white">{n}</span>
      <div><p className="text-sm font-semibold text-slate-900">{title}</p><p className="mt-1 text-sm text-slate-600">{children}</p></div>
    </li>
  );
}

export function Help() {
  const { me } = useSession();
  const owner = me?.role === "platform_owner";
  const tpl = useLoad(() => api.get<Templates>("/templates"), []);
  const dl = useAction();
  const t = tpl.data;
  return (
    <>
      <PageHeader title="Help & guide" subtitle={owner ? "How an organisation goes from nothing to its first alerts." : "How the daily routine works, and what the file you upload should look like."} />
      <div className="grid max-w-5xl gap-6">
        <Card>
          <CardHeader title={owner ? "Setting up an organisation" : "The daily routine"} icon={Gauge} />
          {owner ? (
            <ol className="divide-y divide-slate-100">
              <Step n={1} title="Create the organisation">Under Organisations, choose New organisation. Pick the kind of activity data and the alert level.</Step>
              <Step n={2} title="Create its administrator">The administrator gets a temporary password, and is asked to change it on first sign-in.</Step>
              <Step n={3} title="Hand over the API key">It is shown once, and only matters if the organisation sends events from its own scripts. Uploading a file needs no key.</Step>
              <Step n={4} title="The administrator uploads a log">From then on alerts appear on their dashboard. You see counts only, never activity.</Step>
            </ol>
          ) : (
            <ol className="divide-y divide-slate-100">
              <Step n={1} title="Upload the latest activity">Data Sources, then Upload activity. Drop the CSV, check how its columns were read, and upload. It is scored straight away.</Step>
              <Step n={2} title="Work through the alerts">Open the Alerts page. Each alert shows what stood out against the person's own normal and against their peers.</Step>
              <Step n={3} title="Decide">Mark it Safe, mark it Suspicious to keep watching, or request a Lock. Lock sends a signed request to your own system. It never locks anything itself.</Step>
              <Step n={4} title="Come back after the next upload">Safe and Suspicious alerts stay on record. A new alert appears only when a day stands out again.</Step>
            </ol>
          )}
        </Card>

        {!owner && (
          <>
            <Card>
              <CardHeader title="What the file should look like" subtitle="A CSV with one row per action." icon={FileSpreadsheet} />
              <div className="space-y-4 p-5 text-sm text-slate-600">
                {t ? (
                  <>
                    <p><b className="text-slate-900">Needed columns:</b> {t.required_columns.join(", ")}.</p>
                    <p><b className="text-slate-900">Optional columns:</b> {t.optional_columns.join(", ")}.</p>
                    <p><b className="text-slate-900">Kinds of action understood:</b> {t.event_types.join(", ")}. Your own words (for example “signed_in”) are matched to these in the upload steps.</p>
                    <p><b className="text-slate-900">Time:</b> {t.timestamps}</p>
                  </>
                ) : <p>{tpl.error ?? "Loading…"}</p>}
                <InfoNote tone="teal" icon={ShieldCheck}><b>Never include content.</b> {t?.never_send ?? "Documents, messages and file contents are never needed and are never read."} Your column names do not need to match: they are matched in the upload steps, and remembered for next time.</InfoNote>
              </div>
            </Card>
            <Card>
              <CardHeader title="Sample files" subtitle="Invented data, to see the format or to try the dashboard." icon={Upload} />
              <div className="grid gap-3 p-5 sm:grid-cols-3">
                {t && Object.entries(t.samples).map(([name, s]) => (
                  <div key={name} className="flex flex-col justify-between rounded-lg border border-slate-200 p-4">
                    <div><p className="text-sm font-semibold capitalize text-slate-900">{name === "users" ? "Users list" : `${name} activity`}</p><p className="mt-1 text-xs text-slate-500">{s.description}</p></div>
                    <Button className="mt-3 self-start" variant="secondary" size="sm" icon={Download} busy={dl.busy} onClick={() => dl.run(() => api.download(s.url, `${name}-sample.csv`))}>Download</Button>
                  </div>
                ))}
              </div>
              {dl.error && <div className="px-5 pb-5"><InfoNote tone="red">{dl.error}</InfoNote></div>}
            </Card>
            <Card>
              <CardHeader title="Reading a risk score" icon={Gauge} />
              <div className="space-y-2 p-5 text-sm text-slate-600">
                <p>Risk runs from 0 to 100 and is a <b>rank among your own people's days</b>, not a probability. 95 means the day was unusual for that person and for the organisation, more than about 95% of days.</p>
                <p>It combines how far the person drifted from their own baseline, a comparison with their peer group, and (once there is enough history) a model trained on your organisation's own data.</p>
                <p>High risk means “worth a look”. It is never a verdict.</p>
              </div>
            </Card>
            <Card>
              <CardHeader title="About Lock" icon={Lock} />
              <p className="p-5 text-sm text-slate-600">Drift Mining never locks an account itself. Requesting a Lock sends a signed request to the address set under Settings, Lock callback, and your own system decides what to do. Lock stays unavailable until that address is set.</p>
            </Card>
          </>
        )}
      </div>
    </>
  );
}
