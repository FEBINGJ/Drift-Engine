import type { ReactNode } from 'react';
import { CheckCircle2, TriangleAlert } from 'lucide-react';
import type { Limit } from '@/api/limits.generated';
import { LAB_LIMITS, VITAL_LIMITS } from '@/api/limits.generated';
import type { MeasurementResult } from '@/api/types';
import { CORE_LABS, EXTRA_LABS, VITAL_NAMES, rangeText, type DeviceChoice, type LabName, type VitalName } from '@/lib/measurements';
import { fmtHours, fmtPatientTime } from '@/lib/format';
import { alertText, bandTone, timesAverage } from '@/lib/risk';
import { Field, Input, RiskBadge, RiskDial, Select } from './ui';

/** A grid of labelled number boxes, one per limit. `errors` is keyed "<prefix>.<name>" like the server's own field names. */
export function NumberGrid<K extends string>({
  names,
  limits,
  values,
  onChange,
  errors,
  prefix,
  idPrefix,
}: {
  names: K[];
  limits: Record<K, Limit>;
  values: Partial<Record<K, string>>;
  onChange: (name: K, value: string) => void;
  errors: Record<string, string>;
  prefix: string;
  idPrefix: string;
}) {
  return (
    <div className="grid gap-x-4 gap-y-3.5 sm:grid-cols-2 lg:grid-cols-3">
      {names.map((name) => {
        const limit = limits[name];
        const id = `${idPrefix}-${name}`;
        return (
          <Field key={name} label={limit.label} htmlFor={id} error={errors[`${prefix}.${name}`]} hint={`${rangeText(limit)}${limit.whole ? ', whole number' : ''}`}>
            <Input
              id={id}
              inputMode="decimal"
              autoComplete="off"
              value={values[name] ?? ''}
              onChange={(e) => onChange(name, e.target.value)}
              invalid={!!errors[`${prefix}.${name}`]}
              placeholder="Not measured"
              rightSlot={limit.unit ? <span className="pr-2 text-xs text-slate-400">{limit.unit}</span> : undefined}
            />
          </Field>
        );
      })}
    </div>
  );
}

export type VitalTexts = Partial<Record<VitalName, string>>;
export type LabTexts = Partial<Record<LabName, string>>;

export function VitalsFields({
  values,
  onChange,
  errors,
  vent,
  onVent,
  oxygen,
  onOxygen,
  idPrefix,
}: {
  values: VitalTexts;
  onChange: (name: VitalName, value: string) => void;
  errors: Record<string, string>;
  vent: DeviceChoice;
  onVent: (v: DeviceChoice) => void;
  oxygen: boolean;
  onOxygen: (v: boolean) => void;
  idPrefix: string;
}) {
  return (
    <div className="space-y-4">
      <NumberGrid names={VITAL_NAMES} limits={VITAL_LIMITS} values={values} onChange={onChange} errors={errors} prefix="vitals" idPrefix={idPrefix} />
      <div className="grid gap-x-4 gap-y-3.5 sm:grid-cols-2">
        <Field label="Invasive ventilation" htmlFor={`${idPrefix}-vent`} error={errors['vitals.on_vent']} hint="“Not on ventilator” ends any ventilation that was open.">
          <Select id={`${idPrefix}-vent`} value={vent} onChange={(e) => onVent(e.target.value as DeviceChoice)}>
            <option value="">Not stated</option>
            <option value="yes">On invasive ventilator from this time</option>
            <option value="no">Not on ventilator</option>
          </Select>
        </Field>
        <Field label="Oxygen" htmlFor={`${idPrefix}-o2`} error={errors['vitals.supplemental_o2']} hint="The model counts any oxygen device charted in the last 12 hours.">
          <Select id={`${idPrefix}-o2`} value={oxygen ? 'yes' : ''} onChange={(e) => onOxygen(e.target.value === 'yes')}>
            <option value="">Not stated</option>
            <option value="yes">An oxygen device is in use</option>
          </Select>
        </Field>
      </div>
    </div>
  );
}

export function LabsFields({ values, onChange, errors, idPrefix }: { values: LabTexts; onChange: (name: LabName, value: string) => void; errors: Record<string, string>; idPrefix: string }) {
  return (
    <div className="space-y-4">
      <NumberGrid names={CORE_LABS} limits={LAB_LIMITS} values={values} onChange={onChange} errors={errors} prefix="labs" idPrefix={idPrefix} />
      <div>
        <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Optional add-ons</p>
        <NumberGrid names={EXTRA_LABS} limits={LAB_LIMITS} values={values} onChange={onChange} errors={errors} prefix="labs" idPrefix={idPrefix} />
      </div>
    </div>
  );
}

/** What a call that adds measurements answers: the new prediction, cautions, and the alert it raised. */
export function ResultSummary({ result, title = 'Saved' }: { result: MeasurementResult; title?: string }): ReactNode {
  const d = result.deterioration;
  const ratio = timesAverage(d.risk_percent, d.average_risk_percent);
  return (
    <div className="space-y-4" data-testid="measurement-result">
      <div className="flex items-center gap-2 text-sm font-semibold text-emerald-700">
        <CheckCircle2 className="h-5 w-5" /> {title}
      </div>
      <div className="flex flex-col items-center gap-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4 sm:flex-row sm:gap-6">
        <RiskDial percent={d.risk_percent} tone={d.band ? bandTone(d.band) : 'Pending'} average={d.average_risk_percent} label={d.band ?? undefined} />
        <div className="space-y-1.5 text-sm text-slate-700">
          <p className="font-semibold text-slate-900">New deterioration prediction</p>
          <p>
            {d.band && <RiskBadge tone={bandTone(d.band)} label={d.band} percent={d.risk_percent} />}
            {ratio && <span className="ml-2 text-xs text-slate-500">{ratio}</span>}
          </p>
          <p className="text-xs text-slate-500">
            At {fmtHours(d.hours_since_icu_admit)} into the stay · {fmtPatientTime(d.made_at)}
          </p>
          {d.band_note && <p className="text-xs leading-relaxed text-slate-500">{d.band_note}</p>}
        </div>
      </div>
      {result.alert && (
        <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-800" role="status">
          <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" /> <span><strong>Alert raised.</strong> {alertText(result.alert)}</span>
        </div>
      )}
      {result.warnings.length > 0 && (
        <ul className="space-y-1.5 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-900">
          {result.warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
