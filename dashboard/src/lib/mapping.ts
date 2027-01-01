import type { Mapping, Preview } from "./types.ts";

/** The fields of our event format an admin can map a column to, with a plain description. */
export const FIELDS: { key: string; label: string; required: boolean; hint: string }[] = [
  { key: "user_id", label: "User", required: true, hint: "Who did it. An id, not a name." },
  { key: "timestamp", label: "Time", required: true, hint: "When it happened." },
  { key: "event_type", label: "Action", required: true, hint: "What happened, such as sign in or download." },
  { key: "outcome", label: "Result", required: false, hint: "Success or failure." },
  { key: "device_id", label: "Device", required: false, hint: "The computer or phone used." },
  { key: "ip_address", label: "IP address", required: false, hint: "Where the request came from." },
  { key: "location", label: "Country or place", required: false, hint: "A short label, not an address." },
  { key: "attributes", label: "Extra details", required: false, hint: "Counts and flags only, never titles or text." },
];

/** Set (or clear, with "") the column for one of our fields. Returns a new mapping and keeps one field per column. */
export function setColumn(m: Mapping, field: string, column: string): Mapping {
  const next: Record<string, string> = {};
  for (const [k, v] of Object.entries(m.column_map)) if (k !== field && !(column && v === column)) next[k] = v;
  if (column) next[field] = column;
  return { ...m, column_map: next };
}

/** Set the meaning of one of the file's action words ("" removes it). */
export function setWord(m: Mapping, word: string, eventType: string): Mapping {
  const next = { ...m.event_type_map };
  if (eventType) next[word] = eventType; else delete next[word];
  return { ...m, event_type_map: next };
}

/** Action words from the check that still have no meaning (so their rows would be refused). */
export function unmappedWords(p: Preview, m: Mapping): string[] {
  return p.event_types.filter((e) => !e.known && !(e.word in m.event_type_map)).map((e) => e.word);
}

/** What stops the Upload button: a required field without a column. */
export function missingRequired(m: Mapping): string[] {
  return FIELDS.filter((f) => f.required && !m.column_map[f.key]).map((f) => f.label);
}

/**
 * Where the choices start after the first check: what the server would use (a saved mapping, or its own reading of the
 * headers), with every field that still has no column filled from the server's suggestion, and every action word that
 * has no meaning given the suggested one. Nothing the server already chose is overwritten.
 */
export function startMapping(p: Preview): Mapping {
  const m: Mapping = {
    ...p.mapping_used,
    column_map: { ...p.mapping_used.column_map },
    event_type_map: { ...p.mapping_used.event_type_map },
    outcome_map: { ...p.mapping_used.outcome_map },
  };
  const used = new Set(Object.values(m.column_map));
  for (const [field, col] of Object.entries(p.suggested_column_map ?? {})) {
    if (!m.column_map[field] && !used.has(col) && p.columns.includes(col)) { m.column_map[field] = col; used.add(col); }
  }
  for (const e of p.event_types) if (!e.known && e.suggestion && !(e.word in m.event_type_map)) m.event_type_map[e.word] = e.suggestion;
  return m;
}

/**
 * Reads the layout of dates like 25/03/2026 09:15 from sample values. Only a layout that is certain is returned:
 * a first number above 12 means day first, a second number above 12 means month first. If both or neither show up
 * (02/03/2026 could be either) or the values are in the standard layout, nothing is returned and the admin chooses.
 */
export function guessDateFormat(values: string[]): string | null {
  const re = /^(\d{1,2})([/.-])(\d{1,2})\2(\d{4})(?:[ T](\d{1,2}):(\d{2})(:(\d{2}))?)?$/;
  let dayFirst = false, monthFirst = false, sep = "", time = "", seen = 0;
  for (const raw of values) {
    const m = re.exec(raw.trim());
    if (!m) continue;
    seen++;
    if (Number(m[1]) > 12) dayFirst = true;
    if (Number(m[3]) > 12) monthFirst = true;
    sep = m[2];
    if (m[5] !== undefined) time = m[7] ? " %H:%M:%S" : " %H:%M";
  }
  if (seen === 0 || dayFirst === monthFirst) return null;
  return (dayFirst ? `%d${sep}%m${sep}%Y` : `%m${sep}%d${sep}%Y`) + time;
}

/** Values of one column from the start of a CSV's text (quotes understood, a row that does not fit is skipped). */
export function columnSample(text: string, column: string, max = 400): string[] {
  const rows: string[][] = [];
  let row: string[] = [], cell = "", quoted = false;
  for (let i = 0; i < text.length && rows.length <= max; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; } else if (c === '"') quoted = false; else cell += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") { row.push(cell); cell = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(cell); cell = "";
      if (row.length > 1 || row[0] !== "") rows.push(row);
      row = [];
    } else cell += c;
  }
  const at = rows[0]?.findIndex((h) => h.trim().replace(/^\uFEFF/, "") === column) ?? -1;
  if (at < 0) return [];
  return rows.slice(1).map((r) => r[at]).filter((v): v is string => typeof v === "string" && v !== "");
}
