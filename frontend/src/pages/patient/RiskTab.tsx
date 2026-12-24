import { useState } from 'react';
import { AlertTriangle, BookOpen, Info, LineChart } from 'lucide-react';
import { usePredictions, useRisk } from '@/api/hooks';
import type { StayDetail, Task } from '@/api/types';
import { isReadmissionAvailable } from '@/api/types';
import { RiskHistoryChart } from '@/components/charts';
import { DeltaText, LoadError, PageSpinner } from '@/components/domain';
import { Card, CardHeader, EmptyState, RiskBadge, RiskDial, Segmented, Select } from '@/components/ui';
import { fmtHours, fmtPatientTime } from '@/lib/format';
import { bandTone, flagLabel, flagTone, timesAverage } from '@/lib/risk';
import { FactorBars } from './RiskCards';

const TASKS = [
  { id: 'deterioration' as Task, label: 'Deterioration' },
  { id: 'readmission' as Task, label: 'Readmission' },
];

export default function RiskTab({ detail }: { detail: StayDetail }) {
  const stayId = detail.stay.stay_id;
  const readmissionReady = isReadmissionAvailable(detail.readmission);
  const [task, setTask] = useState<Task>('deterioration');
  const [chosen, setChosen] = useState<number | undefined>(undefined);

  const history = usePredictions(stayId, task);
  const items = history.data?.items ?? [];
  const latestId = items.length ? items.reduce((a, b) => (b.hours_since_icu_admit > a.hours_since_icu_admit ? b : a)).prediction_id : undefined;
  // A discharged stay has no current deterioration prediction (the stay ended), but its stored ones can still be opened:
  // then the newest stored prediction is shown first.
  const noCurrent = task === 'deterioration' && !detail.deterioration;
  const hasAny = task === 'deterioration' ? !!detail.deterioration || latestId !== undefined : readmissionReady;
  const shownId = chosen ?? (noCurrent ? latestId : undefined);
  const risk = useRisk(stayId, task, hasAny, shownId);

  function switchTask(next: Task) {
    setTask(next);
    setChosen(undefined);
  }

  const r = risk.data;
  const ratio = r ? timesAverage(r.risk_percent, r.average_risk_percent) : null;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <Segmented items={TASKS} value={task} onChange={switchTask} />
        {task === 'deterioration' && items.length > 1 && (
          <div className="ml-auto w-full sm:w-72">
            <Select aria-label="Earlier prediction" value={chosen ?? (noCurrent ? latestId ?? '' : '')} onChange={(e) => setChosen(e.target.value ? Number(e.target.value) : undefined)} data-testid="prediction-select">
              {!noCurrent && <option value="">Latest prediction</option>}
              {[...items].sort((a, b) => b.hours_since_icu_admit - a.hours_since_icu_admit).filter((i) => noCurrent || i.prediction_id !== latestId).map((i) => (
                <option key={i.prediction_id} value={i.prediction_id}>
                  {fmtHours(i.hours_since_icu_admit)} · {i.risk_percent.toFixed(1)}%{i.band ? ` · ${i.band}` : ''}
                </option>
              ))}
            </Select>
          </div>
        )}
      </div>

      {!hasAny ? (
        <Card>
          <EmptyState
            icon={<Info className="h-6 w-6" />}
            title={task === 'readmission' ? 'No readmission result yet' : 'No deterioration prediction yet'}
            description={
              task === 'readmission'
                ? detail.readmission && !readmissionReady && 'message' in detail.readmission
                  ? detail.readmission.message
                  : 'Readmission is predicted once, at discharge.'
                : 'The first prediction is made at hour 6 of the stay.'
            }
          />
        </Card>
      ) : risk.isLoading ? (
        <PageSpinner />
      ) : risk.error ? (
        <LoadError error={risk.error} onRetry={() => void risk.refetch()} />
      ) : (
        r && (
          <>
            <div className="grid gap-5 lg:grid-cols-5">
              <Card className="lg:col-span-2" data-testid="risk-summary">
                <CardHeader title={task === 'deterioration' ? 'Deterioration risk' : 'Readmission risk'} subtitle={`Made at ${fmtHours(r.hours_since_icu_admit)} · ${fmtPatientTime(r.made_at)}`} />
                <div className="flex flex-col items-center px-4 pb-5 pt-2">
                  <RiskDial percent={r.risk_percent} tone={r.band ? bandTone(r.band) : r.flag ? flagTone(r.flag) : 'Pending'} average={r.average_risk_percent} label={r.band ? `${r.band} band` : r.flag ? flagLabel(r.flag) : undefined} />
                  <div className="mt-1 flex flex-wrap items-center justify-center gap-2">
                    {r.band && <RiskBadge tone={bandTone(r.band)} label={r.band} size="lg" />}
                    {r.flag && <RiskBadge tone={flagTone(r.flag)} label={flagLabel(r.flag)} size="lg" />}
                    {task === 'deterioration' && !chosen && detail.deterioration && <DeltaText delta={detail.deterioration?.delta_percent_points} />}
                  </div>
                  {ratio && <p className="mt-1.5 text-xs text-slate-500">{ratio} ({r.average_risk_percent?.toFixed(1)}%)</p>}
                  {r.band_note && <p className="mt-2 text-center text-[11px] leading-relaxed text-slate-500">{r.band_note}</p>}
                  <p className="mt-3 text-center text-[11px] text-slate-400">
                    {r.model_source === 'cross_validated' ? 'Cross-validated: the model had not seen this patient.' : 'Live model: the saved final model.'}
                  </p>
                </div>
              </Card>

              <Card className="lg:col-span-3">
                <CardHeader title="In plain words" icon={<BookOpen className="h-4 w-4" />} />
                <div className="space-y-3 px-4 pb-5 pt-3 sm:px-5">
                  <p className="text-sm leading-relaxed text-slate-800" data-testid="narrative">{r.narrative}</p>
                  {r.warnings.length > 0 && (
                    <ul className="space-y-2" data-testid="warnings">
                      {r.warnings.map((w) => (
                        <li key={w} className="flex gap-2 rounded-lg bg-amber-50 px-3 py-2 text-xs leading-relaxed text-amber-900 ring-1 ring-inset ring-amber-200">
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {w}
                        </li>
                      ))}
                    </ul>
                  )}
                  <details className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600 ring-1 ring-inset ring-slate-200">
                    <summary className="cursor-pointer font-semibold text-slate-700">How to read the factor bars</summary>
                    <p className="mt-2 leading-relaxed">{r.reading_guide}</p>
                  </details>
                </div>
              </Card>
            </div>

            <div className="grid gap-5 xl:grid-cols-5">
              <Card className="xl:col-span-3">
                <CardHeader title="What pushed this estimate" subtitle={`${r.factors.length} biggest factors, with the patient's own values`} />
                <div className="px-4 pb-5 pt-4 sm:px-5">
                  <FactorBars factors={r.factors} showNotes />
                </div>
              </Card>
              <div className="space-y-5 xl:col-span-2">
                <Card>
                  <CardHeader title="By type of measurement" subtitle="Net push of each group of inputs" />
                  <ul className="divide-y divide-slate-100 px-4 pb-2 sm:px-5" data-testid="group-list">
                    {r.groups.map((g) => (
                      <li key={g.group} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                        <span className="text-slate-700">{g.group}</span>
                        <span className={g.direction === 'raises' ? 'font-semibold text-red-600' : 'font-semibold text-emerald-600'}>{g.direction === 'raises' ? 'raises' : 'lowers'}</span>
                      </li>
                    ))}
                    <li className="py-2.5 text-xs text-slate-500">
                      {r.rest.n_inputs} smaller inputs together {r.rest.net_contribution >= 0 ? 'raise' : 'lower'} the estimate slightly.
                    </li>
                  </ul>
                </Card>
                <Card>
                  <CardHeader title="About the model" icon={<Info className="h-4 w-4" />} />
                  <dl className="space-y-2 px-4 pb-5 pt-3 text-xs sm:px-5" data-testid="model-info">
                    <Row k="Model" v={r.model_info.model} />
                    <Row k="Inputs" v={r.model_info.feature_set} />
                    <Row k="Trained on" v={r.model_info.trained_on} />
                    {r.model_info.cv_auroc != null && (
                      <Row k="Cross-validated AUROC" v={`${r.model_info.cv_auroc.toFixed(2)}${r.model_info.cv_auroc_ci ? ` (95% CI ${r.model_info.cv_auroc_ci.map((x) => x.toFixed(2)).join(' to ')})` : ''}`} />
                    )}
                    <p className="rounded-lg bg-slate-50 px-3 py-2 leading-relaxed text-slate-600 ring-1 ring-inset ring-slate-200">{r.model_info.verdict}</p>
                  </dl>
                </Card>
              </div>
            </div>
          </>
        )
      )}

      {task === 'deterioration' && (
        <Card>
          <CardHeader title="Risk over the stay" subtitle="Each dot is one stored prediction; its colour is the band" icon={<LineChart className="h-4 w-4" />} />
          <div className="px-3 pb-4 pt-3 sm:px-4">
            {history.isLoading ? (
              <PageSpinner />
            ) : history.error ? (
              <LoadError error={history.error} onRetry={() => void history.refetch()} />
            ) : items.length ? (
              <>
                <RiskHistoryChart items={items} average={detail.deterioration?.average_risk_percent} />
                <div className="mt-3 max-h-64 overflow-auto rounded-lg border border-slate-200">
                  <table className="w-full text-sm" data-testid="history-table">
                    <thead className="sticky top-0 bg-slate-50 text-left text-[11px] uppercase tracking-wide text-slate-500">
                      <tr><th className="px-3 py-2 font-semibold">Stay hour</th><th className="px-3 py-2 font-semibold">Risk</th><th className="px-3 py-2 font-semibold">Band</th><th className="px-3 py-2 font-semibold">NEWS2</th></tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {[...items].sort((a, b) => b.hours_since_icu_admit - a.hours_since_icu_admit).map((i) => (
                        <tr key={i.prediction_id}>
                          <td className="px-3 py-1.5 text-slate-600">{fmtHours(i.hours_since_icu_admit)}</td>
                          <td className="px-3 py-1.5 tabular-nums">{i.risk_percent.toFixed(1)}%</td>
                          <td className="px-3 py-1.5">{i.band ? <RiskBadge tone={bandTone(i.band)} label={i.band} /> : '—'}</td>
                          <td className="px-3 py-1.5 tabular-nums text-slate-600">{i.news2 ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            ) : (
              <p className="py-8 text-center text-sm text-slate-500">No predictions stored for this stay yet.</p>
            )}
          </div>
        </Card>
      )}
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="shrink-0 text-slate-500">{k}</dt>
      <dd className="text-right font-medium text-slate-800">{v}</dd>
    </div>
  );
}
