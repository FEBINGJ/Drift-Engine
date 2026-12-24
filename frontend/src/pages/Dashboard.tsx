import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Activity, ArrowRight, BedDouble, Bell, ClipboardCheck, Clock, FastForward, Pause, Play, RotateCcw, ShieldAlert } from 'lucide-react';
import { useAdvance, useAlerts, useMonitoringState, useReset, useStays, useSummary } from '@/api/hooks';
import type { StayRow } from '@/api/types';
import { useAuth } from '@/auth/AuthContext';
import { AlertRow, LoadError, PageSpinner, StayTable } from '@/components/domain';
import { useToast } from '@/components/Toast';
import { Button, Card, CardHeader, EmptyState, Modal, PageHeader, Select } from '@/components/ui';
import { cn } from '@/lib/cn';
import { userMessage } from '@/lib/errors';
import { fmtRealTime, plural, timeAgo } from '@/lib/format';
import { useAutoPlay } from '@/hooks/useAutoPlay';

/** Auto-play speeds: the pause between one step (one replay step = 6 patient hours) and the next. */
const SPEEDS = [
  { value: '6000', label: 'Slow · a step every 6 s' },
  { value: '3000', label: 'Normal · every 3 s' },
  { value: '1000', label: 'Fast · every second' },
];

function Tile({ to, icon, label, value, note, tone }: { to: string; icon: ReactNode; label: string; value: number | undefined; note: string; tone: string }) {
  return (
    <Link to={to} className="group block rounded-xl border border-slate-200/90 bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.04)] transition hover:border-blue-300 hover:shadow-md sm:p-5">
      <div className="flex items-center justify-between">
        <span className={cn('grid h-10 w-10 place-items-center rounded-xl', tone)}>{icon}</span>
        <ArrowRight className="h-4 w-4 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-blue-500" />
      </div>
      <p className="mt-3 text-3xl font-bold tabular-nums text-navy-900" data-testid={`tile-${label}`}>{value ?? '–'}</p>
      <p className="mt-0.5 text-sm font-medium text-slate-700">{label}</p>
      <p className="mt-0.5 text-xs text-slate-500">{note}</p>
    </Link>
  );
}

/** The replay clock: everybody sees where it is, an administrator can move it. */
function ReplayBar() {
  const { isAdmin } = useAuth();
  const { data, error, refetch } = useMonitoringState();
  const advance = useAdvance();
  const reset = useReset();
  const toast = useToast();
  const [steps, setSteps] = useState('1');
  const [confirmReset, setConfirmReset] = useState(false);
  const [speed, setSpeed] = useState('3000');

  // Auto-play: one step at a time through the same endpoint as the Advance button, so it writes the same audit rows. It stops by itself at the
  // end of the replay or on an error, and when the page is left.
  const player = useAutoPlay(
    async () => {
      const r = await advance.mutateAsync(1);
      if (r.new_alerts > 0) toast({ kind: 'info', title: `${plural(r.new_alerts, 'new alert')} raised`, description: 'Auto-play keeps running. Press Pause to look.' });
      return r;
    },
    Number(speed),
    (end) =>
      toast(
        end.kind === 'finished'
          ? { kind: 'info', title: 'Replay finished', description: 'Every stay has reached its discharge. Use Reset to start again.' }
          : { kind: 'error', title: 'Auto-play stopped', description: userMessage(end.error) },
      ),
  );

  if (error) return <LoadError error={error} onRetry={() => void refetch()} title="Could not read the replay state" />;
  if (!data) return null;

  const doAdvance = () =>
    advance.mutate(Number(steps), {
      onSuccess: (r) =>
        toast(
          r.stays_moved === 0
            ? { kind: 'info', title: 'Nothing left to replay', description: 'Every stay has reached its discharge. Use Reset to start again.' }
            : {
                kind: 'success',
                title: `Moved ${plural(r.stays_moved, 'stay')} forward`,
                description: r.new_alerts > 0 ? `${plural(r.new_alerts, 'new alert')} raised.` : 'No new alerts.',
              },
        ),
      onError: (err) => toast({ kind: 'error', title: 'Could not advance the replay', description: userMessage(err) }),
    });

  const doReset = () =>
    reset.mutate(undefined, {
      onSuccess: () => {
        setConfirmReset(false);
        toast({ kind: 'success', title: 'Replay reset', description: 'Every dataset stay is back at the start.' });
      },
      onError: (err) => {
        setConfirmReset(false);
        toast({ kind: 'error', title: 'Could not reset the replay', description: userMessage(err) });
      },
    });

  return (
    <Card className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5">
      <div className="flex items-center gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-blue-50 text-blue-600">
          <Clock className="h-5 w-5" />
        </span>
        <div>
          <p className="text-sm font-semibold text-slate-900">
            Replay step <span data-testid="replay-step">{data.replay_step}</span>
            <span className="font-normal text-slate-500"> · {data.step_hours} hours per step</span>
          </p>
          <p className="text-xs text-slate-500">
            {data.last_advanced_at ? `Last moved ${timeAgo(data.last_advanced_at)} by ${data.last_advanced_by ?? 'unknown'} (${fmtRealTime(data.last_advanced_at)})` : 'Not moved yet. Every dataset stay is at its start.'}
          </p>
        </div>
      </div>
      {isAdmin ? (
        <div className="flex flex-wrap items-center gap-2">
          <div className="w-36">
            <Select value={steps} onChange={(e) => setSteps(e.target.value)} aria-label="Steps to advance">
              {[1, 2, 3, 4].map((n) => (
                <option key={n} value={n}>{n} step{n > 1 ? 's' : ''} · {n * data.step_hours} h</option>
              ))}
            </Select>
          </div>
          <Button icon={<FastForward className="h-4 w-4" />} loading={advance.isPending && !player.playing} disabled={player.playing} onClick={doAdvance}>Advance</Button>
          <span className="hidden h-6 w-px bg-slate-200 sm:block" aria-hidden />
          <div className="w-48">
            <Select value={speed} onChange={(e) => setSpeed(e.target.value)} aria-label="Auto-play speed">
              {SPEEDS.map((s) => (
                <option key={s.value} value={s.value}>{s.label}</option>
              ))}
            </Select>
          </div>
          <Button
            variant={player.playing ? 'secondary' : 'primary'}
            icon={player.playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
            onClick={player.playing ? player.stop : player.start}
            data-testid="replay-play"
          >
            {player.playing ? 'Pause' : 'Play'}
          </Button>
          <Button variant="secondary" icon={<RotateCcw className="h-4 w-4" />} onClick={() => { player.stop(); setConfirmReset(true); }}>Reset</Button>
        </div>
      ) : (
        <p className="text-xs text-slate-500">Only an administrator can move the replay clock.</p>
      )}
      <Modal
        open={confirmReset}
        onClose={() => setConfirmReset(false)}
        title="Reset the replay?"
        description="Every dataset stay goes back to the start of its replay. Patients you entered, notes, acknowledgements and the audit log are kept."
        icon={<RotateCcw className="h-5 w-5" />}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmReset(false)}>Cancel</Button>
            <Button variant="danger" loading={reset.isPending} onClick={doReset}>Reset replay</Button>
          </>
        }
      >
        <p className="text-sm text-slate-600">Alerts that appear again as the replay moves are the same ones; an alert somebody already acknowledged stays acknowledged.</p>
      </Modal>
    </Card>
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  const { data: s, error: sErr, refetch: refetchSummary } = useSummary();
  const top = useStays({ status: 'in_icu', sort: '-deterioration_risk', page_size: 8 });
  const alerts = useAlerts({ status: 'open', page_size: 5 }, true);

  return (
    <div className="space-y-5 sm:space-y-6">
      <PageHeader title={`Welcome, ${user?.display_name ?? ''}`} subtitle="Where the patients stand now, and who needs a look first." />

      <ReplayBar />

      {sErr ? (
        <LoadError error={sErr} onRetry={() => void refetchSummary()} title="Could not load the summary" />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
            <Tile to="/patients?status=in_icu" icon={<BedDouble className="h-5 w-5" />} label="In ICU now" value={s?.in_icu} note={s ? `of ${plural(s.stays_total, 'stay')} · ${s.discharged} discharged` : ' '} tone="bg-blue-50 text-blue-600" />
            <Tile to="/patients?status=in_icu&band=High" icon={<Activity className="h-5 w-5" />} label="High deterioration risk" value={s?.deterioration_high} note="latest prediction in the High band" tone="bg-red-50 text-red-600" />
            <Tile to="/patients?status=discharged" icon={<ClipboardCheck className="h-5 w-5" />} label="Readmission above cut-off" value={s?.readmission_flagged} note="at ICU discharge" tone="bg-violet-50 text-violet-600" />
            <Tile to="/alerts" icon={<Bell className="h-5 w-5" />} label="Open alerts" value={s?.open_alerts} note="waiting to be acknowledged" tone="bg-amber-50 text-amber-600" />
          </div>
          {s && s.not_started > 0 && (
            <p className="-mt-2 text-xs text-slate-500">
              {plural(s.not_started, 'stay')} not started yet at this replay step. They appear in the list when the replay reaches their ICU admission.
            </p>
          )}
        </>
      )}

      <div className="grid gap-5 sm:gap-6 xl:grid-cols-[1.7fr_1fr]">
        <Card className="overflow-hidden">
          <CardHeader
            title="Highest deterioration risk"
            subtitle="Patients in the ICU, highest latest prediction first"
            icon={<ShieldAlert className="h-4 w-4" />}
            action={<Link to="/patients?status=in_icu" className="inline-flex items-center gap-1 text-sm font-semibold text-blue-600 hover:text-blue-700">View all <ArrowRight className="h-4 w-4" /></Link>}
            className="pb-4"
          />
          {top.isLoading ? (
            <PageSpinner />
          ) : top.error ? (
            <div className="p-4"><LoadError error={top.error} onRetry={() => void top.refetch()} /></div>
          ) : (
            <StayTable
              compact
              rows={(top.data?.items ?? []) as StayRow[]}
              empty={<EmptyState icon={<BedDouble className="h-6 w-6" />} title="Nobody in the ICU at this replay step" description="Ask an administrator to advance the replay, or add a patient." />}
            />
          )}
        </Card>

        <Card className="overflow-hidden">
          <CardHeader title="Open alerts" subtitle="Newest first" icon={<Bell className="h-4 w-4" />} action={<Link to="/alerts" className="inline-flex items-center gap-1 text-sm font-semibold text-blue-600 hover:text-blue-700">All alerts <ArrowRight className="h-4 w-4" /></Link>} className="pb-4" />
          {alerts.isLoading ? (
            <PageSpinner />
          ) : alerts.error ? (
            <div className="p-4"><LoadError error={alerts.error} onRetry={() => void alerts.refetch()} /></div>
          ) : alerts.data && alerts.data.items.length ? (
            <div className="divide-y divide-slate-100 border-t border-slate-100">
              {alerts.data.items.map((a) => (
                <AlertRow key={a.alert_id} alert={a} compact />
              ))}
            </div>
          ) : (
            <EmptyState icon={<Bell className="h-6 w-6" />} title="No open alerts" description="New alerts appear here when a risk enters the High band." />
          )}
        </Card>
      </div>
    </div>
  );
}
