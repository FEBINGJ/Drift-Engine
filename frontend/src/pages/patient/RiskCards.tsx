import { Activity, ClipboardCheck, Gauge, Hourglass } from 'lucide-react';
import type { Factor, PredictionCurrent, Readmission, StayDetail, StayStatus } from '@/api/types';
import { isReadmissionAvailable } from '@/api/types';
import { DeltaText } from '@/components/domain';
import { Card, CardHeader, RiskBadge, RiskDial } from '@/components/ui';
import { cn } from '@/lib/cn';
import { fmtHours } from '@/lib/format';
import { bandTone, flagLabel, flagTone, news2Tone, timesAverage } from '@/lib/risk';

function Placeholder({ icon, title, text }: { icon: React.ReactNode; title: string; text: string }) {
  return (
    <div className="flex flex-col items-center px-4 pb-8 pt-6 text-center">
      <span className="grid h-12 w-12 place-items-center rounded-full bg-slate-100 text-slate-400">{icon}</span>
      <p className="mt-3 text-sm font-semibold text-slate-800">{title}</p>
      <p className="mt-1 max-w-xs text-xs leading-relaxed text-slate-500">{text}</p>
    </div>
  );
}

function Provenance({ p }: { p: Pick<PredictionCurrent, 'model_source' | 'hours_since_icu_admit'> }) {
  return (
    <p className="mt-3 text-center text-[11px] text-slate-400">
      Made at {fmtHours(p.hours_since_icu_admit)} ·{' '}
      {p.model_source === 'cross_validated' ? 'cross-validated (the model had not seen this patient)' : 'live model, saved final model'}
    </p>
  );
}

export function DeteriorationCard({ prediction, status }: { prediction: PredictionCurrent | null; status: StayStatus }) {
  const ratio = prediction ? timesAverage(prediction.risk_percent, prediction.average_risk_percent) : null;
  return (
    <Card className="flex flex-col">
      <CardHeader title="Deterioration risk" subtitle="Invasive ventilation or death within 24 h" icon={<Activity className="h-4 w-4" />} />
      {prediction ? (
        <div className="flex flex-1 flex-col items-center px-4 pb-5 pt-2" data-testid="deterioration-card">
          <RiskDial percent={prediction.risk_percent} tone={prediction.band ? bandTone(prediction.band) : 'Pending'} average={prediction.average_risk_percent} label={prediction.band ? `${prediction.band} band` : undefined} />
          <div className="mt-1 flex flex-wrap items-center justify-center gap-2">
            {prediction.band && <RiskBadge tone={bandTone(prediction.band)} label={prediction.band} size="lg" />}
            <DeltaText delta={prediction.delta_percent_points} />
          </div>
          {ratio && <p className="mt-1.5 text-xs text-slate-500">{ratio} ({prediction.average_risk_percent?.toFixed(1)}%)</p>}
          {prediction.band_note && <p className="mt-2 max-w-sm text-center text-[11px] leading-relaxed text-slate-500">{prediction.band_note}</p>}
          <Provenance p={prediction} />
        </div>
      ) : (
        <Placeholder
          icon={<Hourglass className="h-5 w-5" />}
          title={status === 'discharged' ? 'Not tracked after discharge' : status === 'not_started' ? 'The stay has not started' : 'No prediction yet'}
          text={status === 'in_icu' ? 'The first deterioration prediction is made at hour 6 of the stay, once there is enough data.' : status === 'discharged' ? 'Deterioration is predicted only while the patient is in the ICU. Earlier predictions are under Risk analysis.' : 'Deterioration is predicted only while the patient is in the ICU.'}
        />
      )}
    </Card>
  );
}

export function ReadmissionCard({ readmission }: { readmission: Readmission | null }) {
  return (
    <Card className="flex flex-col">
      <CardHeader title="Readmission risk" subtitle="Back in the ICU within 30 days" icon={<ClipboardCheck className="h-4 w-4" />} />
      {isReadmissionAvailable(readmission) ? (
        <div className="flex flex-1 flex-col items-center px-4 pb-5 pt-2" data-testid="readmission-card">
          <RiskDial percent={readmission.risk_percent} tone={readmission.flag ? flagTone(readmission.flag) : 'Pending'} average={readmission.average_risk_percent} label={readmission.flag ? flagLabel(readmission.flag) : undefined} />
          <div className="mt-1">{readmission.flag && <RiskBadge tone={flagTone(readmission.flag)} label={flagLabel(readmission.flag)} size="lg" />}</div>
          {readmission.band_note && <p className="mt-2 max-w-sm text-center text-[11px] leading-relaxed text-slate-500">{readmission.band_note}</p>}
          <Provenance p={readmission} />
        </div>
      ) : (
        <Placeholder
          icon={<Hourglass className="h-5 w-5" />}
          title={readmission?.status === 'not_applicable' ? 'Not applicable' : 'Not calculated yet'}
          text={readmission?.message ?? 'The readmission risk is calculated once, when the patient leaves the ICU.'}
        />
      )}
    </Card>
  );
}

export function ScoresCard({ scores }: { scores: StayDetail['scores'] }) {
  return (
    <Card className="flex flex-col">
      <CardHeader title="Bedside scores" subtitle="NEWS2 and MEWS, for comparison" icon={<Gauge className="h-4 w-4" />} />
      <div className="space-y-3 px-4 pb-5 pt-4 sm:px-5" data-testid="scores-card">
        {scores?.news2 ? (
          <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2.5">
            <div>
              <p className="text-sm font-semibold text-slate-800">NEWS2</p>
              <p className="text-[11px] text-slate-500">National Early Warning Score 2</p>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-2xl font-bold tabular-nums text-slate-900">{scores.news2.value}</span>
              <RiskBadge tone={news2Tone(scores.news2.band)} label={scores.news2.band} size="sm" />
            </div>
          </div>
        ) : (
          <p className="rounded-lg bg-slate-50 px-3 py-2.5 text-sm text-slate-500">NEWS2 could not be calculated for this point in the stay: it needs recent vital signs, and none were available for it.</p>
        )}
        {scores?.mews && (
          <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2.5">
            <div>
              <p className="text-sm font-semibold text-slate-800">MEWS</p>
              <p className="text-[11px] text-slate-500">Modified Early Warning Score</p>
            </div>
            <span className="text-2xl font-bold tabular-nums text-slate-900">{scores.mews.value}</span>
          </div>
        )}
        <p className="text-[11px] leading-relaxed text-slate-500">Simple scores calculated from the latest vital signs. In the test data the AI model could not be told apart from them, so they are shown beside it.</p>
      </div>
    </Card>
  );
}

/* ------------------------------------------------------------------ factors */

const STRENGTH: Record<Factor['strength'], string> = { large: 'Large effect', medium: 'Medium effect', small: 'Small effect' };

/** Each bar starts at the middle: to the right pushes the risk up, to the left pushes it down. All bars of one list share one scale. */
export function FactorBars({ factors, showNotes = false }: { factors: Factor[]; showNotes?: boolean }) {
  const max = Math.max(0.0001, ...factors.map((f) => Math.abs(f.contribution)));
  return (
    <ul className="space-y-3.5" data-testid="factor-list">
      {factors.map((f) => {
        const up = f.direction === 'raises';
        const width = `${Math.max(3, (Math.abs(f.contribution) / max) * 50)}%`;
        return (
          <li key={f.feature}>
            <div className="flex items-baseline justify-between gap-3">
              <p className="min-w-0 text-sm font-medium leading-snug text-slate-800">{f.label}</p>
              <p className="shrink-0 text-sm font-semibold tabular-nums text-slate-900">{f.value_text}</p>
            </div>
            <div className="mt-1.5 flex items-center gap-2">
              <div className="relative h-2 flex-1 rounded-full bg-slate-100" role="img" aria-label={`${f.direction} the risk, ${STRENGTH[f.strength].toLowerCase()}`}>
                <span className="absolute inset-y-0 left-1/2 w-px bg-slate-300" />
                <span className={cn('absolute inset-y-0 rounded-full', up ? 'left-1/2 bg-red-400' : 'right-1/2 bg-emerald-500')} style={{ width }} />
              </div>
              <span className={cn('w-28 shrink-0 text-right text-[11px] font-semibold', up ? 'text-red-600' : 'text-emerald-600')} title={`${(f.share * 100).toFixed(0)}% of the total push of all factors`}>
                {up ? 'raises risk' : 'lowers risk'} · {STRENGTH[f.strength].split(' ')[0]!.toLowerCase()}
              </span>
            </div>
            <p className="mt-0.5 text-[11px] text-slate-400">{f.group}</p>
            {showNotes && f.note && <p className="mt-0.5 text-xs leading-relaxed text-slate-500">{f.note}</p>}
          </li>
        );
      })}
    </ul>
  );
}
