/** How the API's risk results are shown. One place, so the list, the patient page and the alerts all say the same thing. */
import type { Tone } from "@/components/ui";
import type { Band, Flag, StayRow, StayStatus } from "@/api/types";

export const bandTone = (band: Band): Tone => band;
export const flagTone = (flag: Flag): Tone => (flag === "Flagged" ? "Flagged" : "Clear");

/**
 * What the screen SAYS for a readmission flag. The API keeps "Flagged" / "Not flagged" (a fixed contract), but "Flagged" sounds like a
 * prediction that the patient will come back. It only means the model's score passed the screening cut-off, and in cross-validation
 * about as many stays above the cut-off were readmitted as stays in general. So the screen says "Above cut-off" / "Below cut-off".
 */
export const flagLabel = (flag: Flag): string => (flag === "Flagged" ? "Above cut-off" : "Below cut-off");

export const FLAG_HELP = "The model's score is above the screening cut-off. This is a screening signal, not a prediction that the patient will be readmitted.";

/** The text of an alert. Readmission alerts are worded here, so alerts stored with the older "flagged" wording read the same as new ones. */
export function alertText(alert: { alert_type: string; message: string; risk_percent: number }): string {
  if (alert.alert_type === "readmission_flag") return `Readmission score above the screening cut-off at ICU discharge (${alert.risk_percent.toFixed(1)}%).`;
  return alert.message;
}

/** NEWS2 bands of the API: Low / Medium / High */
export function news2Tone(band: "Low" | "Medium" | "High"): Tone {
  return band === "Low" ? "Low" : band === "Medium" ? "Moderate" : "High";
}

export const STATUS_LABEL: Record<StayStatus, string> = { not_started: "Not started", in_icu: "In ICU", discharged: "Discharged" };

export interface Badge {
  tone: Tone;
  label: string;
  percent: number | null;
  title?: string;
}

/** The deterioration cell of a list row. Null = nothing to show a badge for (explained by `empty`). */
export function deteriorationBadge(row: StayRow): { badge: Badge | null; empty: string } {
  const d = row.deterioration;
  if (d && d.band) return { badge: { tone: bandTone(d.band), label: d.band, percent: d.risk_percent }, empty: "" };
  if (row.status === "discharged") return { badge: null, empty: "Stay ended" };
  if (row.status === "not_started") return { badge: null, empty: "Not started" };
  return { badge: null, empty: "First prediction at hour 6" };
}

/** The readmission cell of a list row. */
export function readmissionBadge(row: StayRow): Badge {
  const r = row.readmission;
  if (!r || r.status === "pending") return { tone: "Pending", label: "Pending", percent: null, title: "Calculated at ICU discharge" };
  if (r.status === "not_applicable") return { tone: "Pending", label: "Not applicable", percent: null, title: "The patient died in the ICU" };
  const flag = r.flag ?? "Not flagged";
  return { tone: flagTone(flag), label: flagLabel(flag), percent: r.risk_percent, title: flag === "Flagged" ? FLAG_HELP : undefined };
}

/** How many times the average the risk is: 6.1 with an average of 4.4 -> "1.4× the average" (null when the average is unknown) */
export function timesAverage(percent: number, average: number | null | undefined): string | null {
  if (average == null || average <= 0) return null;
  const ratio = percent / average;
  if (Math.abs(ratio - 1) < 0.05) return "about the average";
  return `${ratio.toFixed(1)}× the average`;
}
