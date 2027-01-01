import type { RawFactor } from "./types.ts";
import { humanize } from "./format.ts";

export interface Factor {
  label: string;        // "drive edit count"
  group: string;        // "Drive editing"
  share: number;        // 0..1, how much of the reason this part is
  text: string;         // one plain sentence about it
  source: "drift" | "model";
}

/** Everyday names for the features whose raw names read badly. Others fall back to the raw name with spaces. */
const FRIENDLY: Record<string, string> = {
  first_logon_hour: "First sign-in", last_activity_hour: "Last activity", last_logoff_hour: "Last sign-out",
  active_span_hours: "Time between first and last activity", offhours_event_share: "Share of activity out of hours",
  offhours_drive_download: "Downloads out of hours", n_new_ips: "New IP addresses", oauth_new_apps: "New third-party apps",
  drive_new_docs: "New documents", drive_unique_docs: "Different documents viewed", total_events: "All activity",
  failed_logon_count: "Failed sign-ins",
};
const nameOf = (feature: string): string => FRIENDLY[feature] ?? humanize(feature);

const num = (x: number): string => (Math.abs(x) >= 100 ? Math.round(x).toLocaleString("en-US") : String(Math.round(x * 10) / 10));

const clock = (h: number): string => {
  const mins = Math.round(h * 60) % 1440;
  return `${String(Math.floor(mins / 60)).padStart(2, "0")}:${String(mins % 60).padStart(2, "0")}`;
};

/** A value written the way a person reads it: a time of day, hours, a percentage, or a plain count. */
function shown(feature: string, v: number): { text: string; kind: "clock" | "other" } {
  if (feature.endsWith("_hour")) return { text: clock(v), kind: "clock" };
  if (feature.endsWith("_hours")) return { text: `${num(v)} hours`, kind: "other" };
  if (feature.endsWith("_share")) return { text: `${Math.round(v * 100)}%`, kind: "other" };
  return { text: num(v), kind: "other" };
}

/**
 * The two scorers explain a day in different shapes. The drift score gives a score plus today's value and the usual one,
 * the model gives a share of its error. Both become the same thing here: a share, and a sentence.
 */
export function normaliseFactors(raw: RawFactor[] | null | undefined, signal: string | null): Factor[] {
  const items = (raw ?? []).filter((f) => f && typeof f.feature === "string");
  if (!items.length) return [];
  const fromModel = (f: RawFactor) => f.source === "model" || typeof f.share === "number";
  const total = items.reduce((s, f) => s + (fromModel(f) ? 0 : Math.max(f.score ?? 0, 0)), 0);
  return items.map((f): Factor => {
    if (fromModel(f)) {
      return { label: nameOf(f.feature), group: f.group, share: Math.min(Math.max(f.share ?? 0, 0), 1), source: "model",
               text: "Higher than the model expects for this user." };
    }
    const have = f.value != null && f.baseline != null;
    let text = "Further from this user's normal than usual.";
    if (have) {
      const now = shown(f.feature, f.value as number), usual = shown(f.feature, f.baseline as number);
      if (now.kind === "clock") {
        text = signal === "drift" ? `Recently around ${now.text}, before that around ${usual.text}.` : `${now.text} today, usually around ${usual.text}.`;
      } else {
        text = signal === "drift" ? `Recently ${now.text} a day, before that ${usual.text}.` : `${now.text} today, usually ${usual.text}.`;
      }
    }
    return { label: nameOf(f.feature), group: f.group, share: total > 0 ? Math.max(f.score ?? 0, 0) / total : 0, source: "drift", text };
  });
}
