import type { ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowDown, ArrowUp, ArrowUpDown, BedDouble, Check, RefreshCw, TriangleAlert } from 'lucide-react';
import { useAcknowledge } from '@/api/hooks';
import { isApiError } from '@/api/client';
import type { Alert, StayRow, StayStatus } from '@/api/types';
import { cn } from '@/lib/cn';
import { userMessage } from '@/lib/errors';
import { fmtDelta, fmtHours, fmtPatientTime, fmtRealTime, sexLabel, shortUnit } from '@/lib/format';
import { alertText, deteriorationBadge, news2Tone, readmissionBadge, STATUS_LABEL } from '@/lib/risk';
import { ALERT_STYLES, AlertIcon, Button, Card, EmptyState, RiskBadge, Spinner } from './ui';
import { useToast } from './Toast';

/* ------------------------------------------------------------------ loading and errors */

export function PageSpinner({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2.5 py-16 text-sm text-slate-500" role="status">
      <Spinner className="h-5 w-5 text-blue-600" /> {label}
    </div>
  );
}

export function LoadError({ error, onRetry, title = 'Could not load this' }: { error: unknown; onRetry?: () => void; title?: string }) {
  const notFound = isApiError(error) && error.status === 404;
  return (
    <Card className="p-2">
      <EmptyState
        icon={<TriangleAlert className="h-6 w-6" />}
        title={notFound ? 'Not found' : title}
        description={notFound ? 'This record does not exist, or it is not visible yet at the current replay time.' : userMessage(error)}
        action={onRetry && !notFound ? <Button variant="secondary" size="sm" icon={<RefreshCw className="h-4 w-4" />} onClick={onRetry}>Try again</Button> : undefined}
      />
    </Card>
  );
}

/* ------------------------------------------------------------------ small pieces */

const STATUS_STYLE: Record<StayStatus, string> = {
  in_icu: 'bg-blue-50 text-blue-700 ring-blue-200',
  discharged: 'bg-slate-100 text-slate-600 ring-slate-200',
  not_started: 'bg-amber-50 text-amber-700 ring-amber-200',
};

export function StatusBadge({ status }: { status: StayStatus }) {
  return <span className={cn('inline-flex items-center whitespace-nowrap rounded-md px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset', STATUS_STYLE[status])}>{STATUS_LABEL[status]}</span>;
}

export function DeltaText({ delta }: { delta: number | null | undefined }) {
  if (delta == null) return null;
  const Icon = delta > 0 ? ArrowUp : delta < 0 ? ArrowDown : null;
  return (
    <span className={cn('inline-flex items-center gap-0.5 text-[11px] font-medium', delta > 0 ? 'text-red-600' : delta < 0 ? 'text-emerald-600' : 'text-slate-400')} title="Change since the previous prediction">
      {Icon && <Icon className="h-3 w-3" />}
      {fmtDelta(delta)}
    </span>
  );
}

function DeteriorationCell({ row }: { row: StayRow }) {
  const { badge, empty } = deteriorationBadge(row);
  if (!badge) return <span className="text-xs text-slate-400">{empty}</span>;
  return (
    <div className="flex items-center gap-2">
      <RiskBadge tone={badge.tone} label={badge.label} percent={badge.percent} />
      <DeltaText delta={row.deterioration?.delta_percent_points} />
    </div>
  );
}

function ReadmissionCell({ row }: { row: StayRow }) {
  const b = readmissionBadge(row);
  return <RiskBadge tone={b.tone} label={b.label} percent={b.percent} title={b.title} />;
}

function News2Cell({ row }: { row: StayRow }) {
  if (!row.news2) return <span className="text-xs text-slate-400">—</span>;
  return <RiskBadge tone={news2Tone(row.news2.band)} label={`NEWS2 ${row.news2.value}`} size="sm" title={`NEWS2 band: ${row.news2.band}`} />;
}

function AlertsCell({ n }: { n: number }) {
  return n > 0 ? (
    <span className="inline-flex min-w-6 items-center justify-center rounded-full bg-red-500 px-2 py-0.5 text-[11px] font-bold text-white">{n}</span>
  ) : (
    <span className="text-xs text-slate-300">—</span>
  );
}

/* ------------------------------------------------------------------ stay table */

export type SortKey = 'patient_id' | 'hours_in_icu' | 'deterioration_risk' | 'open_alerts';

function SortHead({ label, keyName, sort, onSort, className }: { label: string; keyName: SortKey; sort?: string; onSort?: (next: string) => void; className?: string }) {
  if (!onSort) return <th className={cn('px-4 py-3 text-left font-semibold', className)}>{label}</th>;
  const active = sort === keyName || sort === `-${keyName}`;
  const desc = sort === `-${keyName}`;
  const Icon = !active ? ArrowUpDown : desc ? ArrowDown : ArrowUp;
  return (
    <th className={cn('px-4 py-3 text-left font-semibold', className)} aria-sort={active ? (desc ? 'descending' : 'ascending') : 'none'}>
      <button onClick={() => onSort(active && !desc ? `-${keyName}` : active && desc ? keyName : `-${keyName}`)} className={cn('inline-flex items-center gap-1 uppercase tracking-wide', active ? 'text-blue-700' : 'hover:text-slate-800')}>
        {label}
        <Icon className="h-3 w-3" />
      </button>
    </th>
  );
}

export function StayTable({ rows, sort, onSort, empty, compact }: { rows: StayRow[]; sort?: string; onSort?: (next: string) => void; empty?: ReactNode; compact?: boolean }) {
  const navigate = useNavigate();
  if (!rows.length) return <>{empty ?? <EmptyState icon={<BedDouble className="h-6 w-6" />} title="No patients match" description="Try another filter or search." />}</>;
  const open = (r: StayRow) => navigate(`/stays/${r.stay_id}`);
  return (
    <>
      {/* wide screens: table */}
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-y border-slate-200 bg-slate-50/70 text-[11px] uppercase tracking-wide text-slate-500">
              <SortHead label="Patient" keyName="patient_id" sort={sort} onSort={onSort} />
              {!compact && <th className="px-4 py-3 text-left font-semibold">Care unit</th>}
              <th className="px-4 py-3 text-left font-semibold">Status</th>
              <SortHead label="In ICU" keyName="hours_in_icu" sort={sort} onSort={onSort} />
              <SortHead label="Deterioration" keyName="deterioration_risk" sort={sort} onSort={onSort} />
              <th className="px-4 py-3 text-left font-semibold">Readmission</th>
              {!compact && <th className="hidden px-4 py-3 text-left font-semibold xl:table-cell">NEWS2</th>}
              <SortHead label="Alerts" keyName="open_alerts" sort={sort} onSort={onSort} className="text-center" />
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((r) => (
              <tr key={r.stay_id} onClick={() => open(r)} className="cursor-pointer transition hover:bg-blue-50/40" data-testid="stay-row">
                <td className="px-4 py-3">
                  <Link to={`/stays/${r.stay_id}`} onClick={(e) => e.stopPropagation()} className="font-mono text-sm font-semibold text-slate-900 hover:text-blue-700">
                    {r.patient_id}
                  </Link>
                  <div className="text-xs text-slate-500">
                    {r.age} y · {sexLabel(r.sex)} · stay {r.stay_number} of {r.n_stays}{compact && <> · {shortUnit(r.care_unit)}</>}
                    {r.source === 'live_entry' && <span className="ml-1.5 rounded bg-emerald-50 px-1.5 py-px text-[10px] font-semibold text-emerald-700">entered here</span>}
                  </div>
                </td>
                {!compact && <td className="px-4 py-3 text-slate-700" title={r.care_unit}>{shortUnit(r.care_unit)}</td>}
                <td className="px-4 py-3"><StatusBadge status={r.status} /></td>
                <td className="whitespace-nowrap px-4 py-3 tabular-nums text-slate-700">{r.status === 'not_started' ? '—' : fmtHours(r.hours_in_icu)}</td>
                <td className="px-4 py-3"><DeteriorationCell row={r} /></td>
                <td className="px-4 py-3"><ReadmissionCell row={r} /></td>
                {!compact && <td className="hidden px-4 py-3 xl:table-cell"><News2Cell row={r} /></td>}
                <td className="px-4 py-3 text-center"><AlertsCell n={r.open_alerts} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* phones: cards */}
      <ul className="divide-y divide-slate-100 md:hidden">
        {rows.map((r) => (
          <li key={r.stay_id}>
            <Link to={`/stays/${r.stay_id}`} className="block space-y-2 px-4 py-3.5 transition active:bg-slate-50">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-sm font-semibold text-slate-900">{r.patient_id}</span>
                <span className="flex items-center gap-2">
                  {r.open_alerts > 0 && <AlertsCell n={r.open_alerts} />}
                  <StatusBadge status={r.status} />
                </span>
              </div>
              <div className="text-xs text-slate-500">
                {r.age} y · {sexLabel(r.sex)} · {shortUnit(r.care_unit)} · stay {r.stay_number} of {r.n_stays}
              </div>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
                <DeteriorationCell row={r} />
                <ReadmissionCell row={r} />
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

/* ------------------------------------------------------------------ alert row */

export function AckButton({ alert, size = 'sm' }: { alert: Alert; size?: 'sm' | 'md' }) {
  const ack = useAcknowledge();
  const toast = useToast();
  if (alert.status === 'acknowledged') {
    return (
      <span className="inline-flex items-center gap-1 text-xs text-slate-500" title={fmtRealTime(alert.acknowledged_at)}>
        <Check className="h-3.5 w-3.5 text-emerald-600" /> Acknowledged by {alert.acknowledged_by}
      </span>
    );
  }
  return (
    <Button
      size={size}
      variant="secondary"
      loading={ack.isPending}
      onClick={async () => {
        // mutateAsync, not mutate(id, {onSuccess}): the list is read again before the mutation finishes, the acknowledged row leaves the
        // "Open" list and this button is removed from the page, and callbacks given to mutate() are dropped once their component is gone.
        try {
          await ack.mutateAsync(alert.alert_id);
          toast({ kind: 'success', title: 'Alert acknowledged' });
        } catch (err) {
          toast(
            isApiError(err) && err.status === 409
              ? { kind: 'info', title: 'Already acknowledged', description: 'Somebody else acknowledged this alert first. The list has been refreshed.' }
              : { kind: 'error', title: 'Could not acknowledge', description: userMessage(err) },
          );
        }
      }}
    >
      Acknowledge
    </Button>
  );
}

export function AlertRow({ alert, showAck = true, compact = false }: { alert: Alert; showAck?: boolean; compact?: boolean }) {
  const style = ALERT_STYLES[alert.alert_type];
  return (
    <div className={cn('flex flex-col gap-3 border-l-4 px-4 py-3.5', !compact && 'sm:flex-row sm:items-center sm:gap-4', style.border, alert.status === 'acknowledged' && 'opacity-70')} data-testid="alert-row">
      <span className={cn('grid h-9 w-9 shrink-0 place-items-center rounded-full', style.bg)}>
        <AlertIcon type={alert.alert_type} />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className={cn('rounded px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide', style.chip)}>{style.label}</span>
          <Link to={`/stays/${alert.stay_id}`} className="font-mono text-sm font-semibold text-slate-900 hover:text-blue-700">
            Patient {alert.patient_id}
          </Link>
          <span className="text-xs text-slate-400">· {fmtHours(alert.hours_since_icu_admit)} into the stay</span>
        </div>
        <p className="mt-0.5 text-sm text-slate-700">{alertText(alert)}</p>
        <p className="mt-0.5 text-[11px] text-slate-400" title="Patient time of the alert (dates in MIMIC are shifted)">
          {fmtPatientTime(alert.raised_at)}
        </p>
      </div>
      {showAck && <div className={compact ? undefined : 'sm:shrink-0'}><AckButton alert={alert} /></div>}
    </div>
  );
}
