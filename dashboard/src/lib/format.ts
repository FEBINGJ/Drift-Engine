// Small, pure helpers for showing numbers, dates and risk. No React in here so they can be tested with `npm test`.

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-05-04" -> "4 May 2026". A day (no time) is never shifted by the viewer's time zone. */
export function fmtDay(day: string | null | undefined): string {
  if (!day) return "none";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(day);
  if (!m) return day;
  return `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}`;
}

/** "2026-05-04" -> "4 May" (for chart axes). */
export function fmtDayShort(day: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(day);
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]}` : day;
}

/** A moment, shown in the viewer's own time zone: "4 May 2026, 14:05". */
export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "never";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}, ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** "3 minutes ago", "2 days ago". `now` is a parameter so the result can be tested. */
export function ago(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return "never";
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return iso;
  const s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 45) return "just now";
  const unit = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"} ago`;
  if (s < 3600) return unit(Math.round(s / 60), "minute");
  if (s < 86400) return unit(Math.round(s / 3600), "hour");
  return unit(Math.round(s / 86400), "day");
}

export function fmtInt(n: number | null | undefined): string {
  return n == null ? "none" : n.toLocaleString("en-US");
}

export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function fmtRisk(r: number | null | undefined): string {
  return r == null ? "none" : r.toFixed(1);
}

export function plural(n: number, one: string, many?: string): string {
  return `${n.toLocaleString("en-US")} ${n === 1 ? one : (many ?? one + "s")}`;
}

export type Band = "calm" | "watch" | "high";

/** Where a risk sits against the organisation's alert level: high = would alert, watch = within 8 points of it. */
export function band(risk: number | null | undefined, threshold: number): Band {
  if (risk == null) return "calm";
  if (risk >= threshold) return "high";
  if (risk >= threshold - 8) return "watch";
  return "calm";
}

/** "drive_edit_count" -> "drive edit count". */
export function humanize(name: string): string {
  return name.replace(/_/g, " ");
}

const FIELD_NAME: Record<string, string> = { user_id: "User", timestamp: "Time", event_type: "Action" };

/** Turns the file check's technical wording into plain sentences that point at the controls on the page. */
export function plainProblem(text: string): string {
  return text
    .replace(/required column\(s\) not found: ([^.]*?)\./, (_m, list: string) => {
      const names = list.split(";").map((part) => {
        const key = part.trim().split(" ")[0];
        return FIELD_NAME[key] ?? key;
      });
      return `Say which column holds: ${names.join(", ")}.`;
    })
    .replace(/ The file has: \[([^\]]*)\]\./, (_m, cols: string) => ` The columns in your file are: ${cols.replace(/'/g, "").replace(/,\s*/g, ", ")}.`)
    .replace(/ ?Use column_map to say which column is which\./, "")
    .replace(/Map them with event_type_map( \([^)]*\))?\./, "Say what they mean below.")
    .replace(/Map them with outcome_map\./, "Say what they mean below.");
}

export const STATUS_LABEL: Record<string, string> = { open: "Open", safe: "Safe", suspicious: "Suspicious", locked: "Locked" };

/** Plain words for audit actions. */
export function actionLabel(a: string): string {
  const known: Record<string, string> = {
    login: "Signed in", login_failed: "Sign-in failed", password_changed: "Password changed", org_created: "Organisation created",
    org_updated: "Settings changed", api_key_rotated: "API key replaced", callback_secret_rotated: "Callback secret replaced",
    admin_created: "Admin created", admin_updated: "Admin changed", alert_safe: "Marked safe", alert_suspicious: "Marked suspicious",
    alert_locked: "Lock requested", lock_delivered: "Lock request delivered", lock_failed: "Lock request failed",
    lock_retried: "Lock request sent again", scoring_started: "Scoring started", upload_started: "Upload started",
    model_settings_changed: "Model settings changed", model_training_started: "Model training started",
    mapping_saved: "Column mapping saved", mapping_deleted: "Column mapping removed", users_uploaded: "Users file uploaded",
    owner_created: "Platform owner created", password_change_failed: "Password change refused", password_reset_cli: "Password reset by the server",
  };
  return known[a] ?? a.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}
