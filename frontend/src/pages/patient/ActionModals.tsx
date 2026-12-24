/**
 * The three things a person can do to a live stay: record vital signs, add lab results, discharge.
 * Each one opens with the time already filled in (one hour after the stay's latest time), checks the typed values with the same limits the
 * server uses, sends them, and then shows what the server made of them: the new prediction, cautions and any alert raised.
 * If the server still refuses something (a 422 or 409), its message is shown next to the field it names.
 */
import { useEffect, useState } from 'react';
import { FlaskConical, HeartPulse, LogOut } from 'lucide-react';
import { useAddLabs, useAddVitals, useDischarge } from '@/api/hooks';
import { LAB_LIMITS, VITAL_LIMITS } from '@/api/limits.generated';
import type { DischargeOut, MeasurementResult, StayHeader } from '@/api/types';
import { LabsFields, ResultSummary, VitalsFields, type LabTexts, type VitalTexts } from '@/components/MeasurementForm';
import { useToast } from '@/components/Toast';
import { Button, Field, Input, Modal, RiskBadge } from '@/components/ui';
import { fieldErrors, formMessage } from '@/lib/errors';
import { addHours, fmtHours, toApiTime, toInputTime } from '@/lib/format';
import { checkTime, readNumbers, ventValue, type DeviceChoice } from '@/lib/measurements';
import { alertText, flagLabel, flagTone } from '@/lib/risk';

function defaultTime(stay: StayHeader): string {
  return toInputTime(addHours(stay.as_of, 1));
}

function FormError({ text }: { text: string | null }) {
  return text ? (
    <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700" data-testid="form-error">{text}</p>
  ) : null;
}

function TimeField({ id, value, onChange, error, stay, label = 'Time of measurement' }: { id: string; value: string; onChange: (v: string) => void; error?: string; stay: StayHeader; label?: string }) {
  return (
    <Field label={label} htmlFor={id} error={error} hint={`Patient time, no time zone. The stay is at ${fmtHours(stay.hours_in_icu)} now; it began ${stay.intime.replace('T', ' ').slice(0, 16)}.`}>
      <Input id={id} type="datetime-local" value={value} onChange={(e) => onChange(e.target.value)} invalid={!!error} />
    </Field>
  );
}

/* ------------------------------------------------------------------ vitals */
export function RecordVitalsModal({ stay, open, onClose }: { stay: StayHeader; open: boolean; onClose: () => void }) {
  const add = useAddVitals(stay.stay_id);
  const toast = useToast();
  const [time, setTime] = useState(() => defaultTime(stay));
  const [values, setValues] = useState<VitalTexts>({});
  const [vent, setVent] = useState<DeviceChoice>('');
  const [oxygen, setOxygen] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [result, setResult] = useState<MeasurementResult | null>(null);

  // The form starts clean every time it is OPENED, with the time one hour after the stay's newest data. It is deliberately not reset
  // when it closes (a timer after closing could wipe what was typed after a quick reopen), and not while open (saving changes the
  // stay's "as of" time and must not wipe the result on screen).
  useEffect(() => {
    if (!open) return;
    setTime(defaultTime(stay));
    setValues({});
    setVent('');
    setOxygen(false);
    setErrors({});
    setMessage(null);
    setResult(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const close = onClose;

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const apiTime = toApiTime(time);
    const read = readNumbers(values, VITAL_LIMITS, 'vitals');
    const found: Record<string, string> = { ...read.errors };
    const timeProblem = checkTime(apiTime);
    if (timeProblem) found.time = timeProblem;
    const onVent = ventValue(vent);
    const nothing = Object.keys(read.numbers).length === 0 && onVent === undefined && !oxygen;
    setErrors(found);
    setMessage(null);
    if (nothing && !timeProblem) return setMessage('Enter at least one value.');
    if (Object.keys(found).length || !apiTime) return;
    add.mutate(
      { time: apiTime, vitals: { ...read.numbers, ...(onVent !== undefined ? { on_vent: onVent } : {}), ...(oxygen ? { supplemental_o2: true } : {}) } },
      {
        onSuccess: (r) => {
          setResult(r);
          toast({ kind: r.alert ? 'warning' : 'success', title: r.alert ? 'Vitals saved, alert raised' : 'Vitals saved' });
        },
        onError: (err) => {
          setErrors(fieldErrors(err));
          setMessage(formMessage(err));
        },
      },
    );
  }

  return (
    <Modal
      open={open}
      onClose={close}
      size="lg"
      icon={<HeartPulse className="h-5 w-5" />}
      title="Record vital signs"
      description="Leave a box empty if it was not measured. Each save makes a new prediction."
      footer={
        result ? (
          <Button onClick={close}>Done</Button>
        ) : (
          <>
            <Button variant="secondary" onClick={close}>Cancel</Button>
            <Button type="submit" form="vitals-form" loading={add.isPending}>Save and predict</Button>
          </>
        )
      }
    >
      {result ? (
        <ResultSummary result={result} title="Vital signs saved" />
      ) : (
        <form id="vitals-form" onSubmit={submit} noValidate className="space-y-4">
          <TimeField id="vitals-time" value={time} onChange={setTime} error={errors.time} stay={stay} />
          <VitalsFields idPrefix="rv" values={values} onChange={(n, v) => setValues((s) => ({ ...s, [n]: v }))} errors={errors} vent={vent} onVent={setVent} oxygen={oxygen} onOxygen={setOxygen} />
          <FormError text={message} />
        </form>
      )}
    </Modal>
  );
}

/* ------------------------------------------------------------------ labs */
export function AddLabsModal({ stay, open, onClose }: { stay: StayHeader; open: boolean; onClose: () => void }) {
  const add = useAddLabs(stay.stay_id);
  const toast = useToast();
  const [time, setTime] = useState(() => defaultTime(stay));
  const [values, setValues] = useState<LabTexts>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [result, setResult] = useState<MeasurementResult | null>(null);

  useEffect(() => {
    if (!open) return;
    setTime(defaultTime(stay));
    setValues({});
    setErrors({});
    setMessage(null);
    setResult(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const close = onClose;

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const apiTime = toApiTime(time);
    const read = readNumbers(values, LAB_LIMITS, 'labs');
    const found: Record<string, string> = { ...read.errors };
    const timeProblem = checkTime(apiTime, 'The time of the blood draw');
    if (timeProblem) found.time = timeProblem;
    setErrors(found);
    setMessage(null);
    if (Object.keys(read.numbers).length === 0 && !timeProblem) return setMessage('Enter at least one value.');
    if (Object.keys(found).length || !apiTime) return;
    add.mutate(
      { time: apiTime, labs: read.numbers },
      {
        onSuccess: (r) => {
          setResult(r);
          toast({ kind: r.alert ? 'warning' : 'success', title: r.alert ? 'Labs saved, alert raised' : 'Lab results saved' });
        },
        onError: (err) => {
          setErrors(fieldErrors(err));
          setMessage(formMessage(err));
        },
      },
    );
  }

  return (
    <Modal
      open={open}
      onClose={close}
      size="lg"
      icon={<FlaskConical className="h-5 w-5" />}
      title="Add lab results"
      description="Enter what came back from one blood draw. Empty boxes are left out."
      footer={
        result ? (
          <Button onClick={close}>Done</Button>
        ) : (
          <>
            <Button variant="secondary" onClick={close}>Cancel</Button>
            <Button type="submit" form="labs-form" loading={add.isPending}>Save and predict</Button>
          </>
        )
      }
    >
      {result ? (
        <ResultSummary result={result} title="Lab results saved" />
      ) : (
        <form id="labs-form" onSubmit={submit} noValidate className="space-y-4">
          <TimeField id="labs-time" value={time} onChange={setTime} error={errors.time} stay={stay} label="Time of blood draw" />
          <LabsFields idPrefix="al" values={values} onChange={(n, v) => setValues((s) => ({ ...s, [n]: v }))} errors={errors} />
          <FormError text={message} />
        </form>
      )}
    </Modal>
  );
}

/* ------------------------------------------------------------------ discharge */
export function DischargeModal({ stay, open, onClose }: { stay: StayHeader; open: boolean; onClose: () => void }) {
  const discharge = useDischarge(stay.stay_id);
  const toast = useToast();
  const [time, setTime] = useState(() => defaultTime(stay));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [result, setResult] = useState<DischargeOut | null>(null);

  useEffect(() => {
    if (!open) return;
    setTime(defaultTime(stay));
    setErrors({});
    setMessage(null);
    setResult(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const close = onClose;

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const apiTime = toApiTime(time);
    const problem = checkTime(apiTime, 'The discharge time');
    setMessage(null);
    if (problem || !apiTime) return setErrors({ time: problem ?? 'The discharge time is required.' });
    setErrors({});
    discharge.mutate(apiTime, {
      onSuccess: (r) => {
        setResult(r);
        toast({ kind: 'success', title: 'Patient discharged' });
      },
      onError: (err) => {
        setErrors(fieldErrors(err));
        setMessage(formMessage(err));
      },
    });
  }

  const readmission = result?.readmission;
  return (
    <Modal
      open={open}
      onClose={close}
      icon={<LogOut className="h-5 w-5" />}
      title="Discharge from the ICU"
      description="This ends the stay, which cannot be undone. The readmission estimate is made now."
      footer={
        result ? (
          <Button onClick={close}>Done</Button>
        ) : (
          <>
            <Button variant="secondary" onClick={close}>Cancel</Button>
            <Button type="submit" form="discharge-form" variant="danger" loading={discharge.isPending}>Discharge patient</Button>
          </>
        )
      }
    >
      {result && readmission ? (
        <div className="space-y-3" data-testid="discharge-result">
          <p className="text-sm font-semibold text-emerald-700">Discharged. The stay lasted {fmtHours(result.stay.hours_in_icu)}.</p>
          <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-4 text-sm text-slate-700">
            <p className="font-semibold text-slate-900">Readmission estimate</p>
            <p className="mt-1">
              {readmission.flag && <RiskBadge tone={flagTone(readmission.flag)} label={flagLabel(readmission.flag)} percent={readmission.risk_percent} />}
            </p>
            {readmission.band_note && <p className="mt-2 text-xs text-slate-500">{readmission.band_note}</p>}
          </div>
          {result.alert && <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" role="status"><strong>Alert raised.</strong> {alertText(result.alert)}</p>}
          {result.warnings.map((w) => <p key={w} className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">{w}</p>)}
        </div>
      ) : (
        <form id="discharge-form" onSubmit={submit} noValidate className="space-y-4">
          <TimeField id="discharge-time" value={time} onChange={setTime} error={errors.time} stay={stay} label="Discharge time" />
          <FormError text={message} />
        </form>
      )}
    </Modal>
  );
}
