import { useState } from 'react';
import { Info, LogOut, ScrollText, ShieldCheck, User as UserIcon } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useAuditLog } from '@/api/hooks';
import type { AuditQuery } from '@/api/endpoints';
import { useAuth } from '@/auth/AuthContext';
import { LoadError, PageSpinner } from '@/components/domain';
import { Button, Card, CardHeader, EmptyState, Field, Input, PageHeader, Pagination, Tabs, type TabItem } from '@/components/ui';
import { cn } from '@/lib/cn';
import { fmtRealTime } from '@/lib/format';

type Tab = 'profile' | 'about' | 'audit';

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5 border-b border-slate-100 py-3 last:border-0 sm:flex-row sm:items-center sm:gap-4">
      <dt className="w-44 shrink-0 text-sm text-slate-500">{label}</dt>
      <dd className="text-sm font-medium text-slate-900">{children}</dd>
    </div>
  );
}

function Profile() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  if (!user) return null;
  return (
    <Card>
      <CardHeader title="Your account" subtitle="Accounts are created and changed by an administrator. This prototype has no password change or reset." icon={<UserIcon className="h-4 w-4" />} />
      <dl className="px-4 pb-2 pt-3 sm:px-5">
        <Row label="Name">{user.display_name}</Row>
        <Row label="Username"><span className="font-mono">{user.username}</span></Row>
        <Row label="Role">{user.role === 'admin' ? 'Administrator: can also move the replay clock and read the audit log' : 'Clinician: can view patients, enter measurements, add notes and acknowledge alerts'}</Row>
      </dl>
      <div className="border-t border-slate-100 p-4 sm:px-5">
        <Button variant="secondary" icon={<LogOut className="h-4 w-4" />} onClick={() => { logout(); navigate('/login'); }}>Log out</Button>
      </div>
    </Card>
  );
}

function About() {
  return (
    <div className="space-y-5">
      <Card>
        <CardHeader title="What this system is" icon={<Info className="h-4 w-4" />} />
        <div className="space-y-3 px-4 pb-5 pt-3 text-sm leading-relaxed text-slate-700 sm:px-5">
          <p>A research prototype that estimates two risks for adult ICU patients and shows what moved each estimate. It is a decision-support demonstration, not a medical device. It does not diagnose, and it must not be used to decide treatment.</p>
          <ul className="list-disc space-y-1.5 pl-5">
            <li><strong>Deterioration</strong>: the chance that invasive ventilation starts or the patient dies within the next 24 hours, recalculated every 6 hours of the stay.</li>
            <li><strong>Readmission</strong>: the chance of returning to the ICU within 30 days, calculated once, at ICU discharge.</li>
            <li><strong>Bands</strong> (Low, Moderate or High for deterioration) and the readmission cut-off (Above or Below) are set by the server. They compare a patient with the training data; they are not absolute probabilities of harm. Readmission has no bands: in cross-validation a stay above the cut-off was about as likely to be readmitted as any other stay, so read it as a screening signal only.</li>
          </ul>
        </div>
      </Card>
      <Card>
        <CardHeader title="Know the limits" icon={<ShieldCheck className="h-4 w-4" />} />
        <div className="space-y-3 px-4 pb-5 pt-3 text-sm leading-relaxed text-slate-700 sm:px-5">
          <ul className="list-disc space-y-1.5 pl-5">
            <li>Built and tested on the MIMIC-IV <em>demo</em> only: 100 patients and 140 ICU stays. That is small, so every accuracy figure has a wide margin of error.</li>
            <li>The models separate patients only a little better than chance, and not clearly better than the NEWS2 and MEWS early-warning scores shown beside them. The Risk analysis tab shows the exact figures for each prediction.</li>
            <li>The High band is common by design, so alerts can be frequent. Acknowledge them rather than treat each as an emergency.</li>
            <li>Dates in MIMIC are shifted by decades to protect privacy. Screens lead with <em>hours since ICU admission</em> for that reason.</li>
            <li>Patients you add here are not real people. Their results come from the same model with the values you enter.</li>
          </ul>
        </div>
      </Card>
    </div>
  );
}

const PAGE_SIZE = 20;

function AuditLog() {
  const [page, setPage] = useState(1);
  const [user, setUser] = useState('');
  const [action, setAction] = useState('');
  const query: AuditQuery = { page, page_size: PAGE_SIZE };
  if (user.trim()) query.user = user.trim();
  if (action.trim()) query.action = action.trim();
  const { data, error, isLoading, refetch } = useAuditLog(query, true);

  return (
    <Card className="overflow-hidden">
      <CardHeader title="Audit log" subtitle="Who did what, newest first. Times are in your own time zone. Note text and passwords are never recorded." icon={<ScrollText className="h-4 w-4" />} />
      <div className="grid gap-3 p-4 sm:grid-cols-2 sm:p-5">
        <Field label="User" htmlFor="audit-user" hint="Exact user name. Failed logins are recorded as “unknown”.">
          <Input id="audit-user" value={user} onChange={(e) => { setUser(e.target.value); setPage(1); }} placeholder="e.g. dr.smith" />
        </Field>
        <Field label="Action" htmlFor="audit-action" hint="e.g. login, patient.view (once per record per 15 min), patient.create, measurement.create, alert.acknowledge">
          <Input id="audit-action" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }} placeholder="Any action" />
        </Field>
      </div>
      {isLoading ? (
        <PageSpinner />
      ) : error ? (
        <div className="p-4"><LoadError error={error} onRetry={() => void refetch()} /></div>
      ) : data && data.items.length ? (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-y border-slate-200 bg-slate-50/70 text-left text-[11px] uppercase tracking-wide text-slate-500">
                  <th className="px-4 py-2.5 font-semibold">Time</th>
                  <th className="px-4 py-2.5 font-semibold">User</th>
                  <th className="px-4 py-2.5 font-semibold">Action</th>
                  <th className="px-4 py-2.5 font-semibold">Object</th>
                  <th className="px-4 py-2.5 font-semibold">Outcome</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100" data-testid="audit-rows">
                {data.items.map((a) => (
                  <tr key={a.id}>
                    <td className="whitespace-nowrap px-4 py-2.5 text-slate-600">{fmtRealTime(a.at)}</td>
                    <td className="px-4 py-2.5 font-medium text-slate-900">{a.user}</td>
                    <td className="px-4 py-2.5 font-mono text-xs text-slate-700">{a.action}</td>
                    <td className="px-4 py-2.5 font-mono text-xs text-slate-500">{a.object ?? '—'}</td>
                    <td className="px-4 py-2.5">
                      <span className={cn('rounded-md px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset', a.outcome === 'ok' ? 'bg-emerald-50 text-emerald-700 ring-emerald-200' : 'bg-red-50 text-red-700 ring-red-200')}>{a.outcome}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="border-t border-slate-100 px-4 py-3 sm:px-5">
            <Pagination page={data.page} pageCount={Math.max(1, Math.ceil(data.total / data.page_size))} total={data.total} pageSize={data.page_size} onPage={setPage} />
          </div>
        </>
      ) : (
        <EmptyState icon={<ScrollText className="h-6 w-6" />} title="No entries match" description="Try clearing the filters." />
      )}
    </Card>
  );
}

export default function Settings() {
  const { isAdmin } = useAuth();
  const [tab, setTab] = useState<Tab>('profile');
  const items: TabItem<Tab>[] = [
    { id: 'profile', label: 'Profile', icon: <UserIcon className="h-4 w-4" /> },
    { id: 'about', label: 'About & limits', icon: <Info className="h-4 w-4" /> },
    ...(isAdmin ? [{ id: 'audit' as const, label: 'Audit log', icon: <ScrollText className="h-4 w-4" /> }] : []),
  ];
  return (
    <div className="space-y-5">
      <PageHeader title="Settings" subtitle="Your account, what the system can and cannot do, and (for administrators) the audit log." />
      <Tabs items={items} value={tab} onChange={setTab} />
      {tab === 'profile' && <Profile />}
      {tab === 'about' && <About />}
      {tab === 'audit' && isAdmin && <AuditLog />}
    </div>
  );
}
