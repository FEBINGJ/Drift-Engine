// Run with:  npm test      (Node's own test runner, nothing extra to install)
import { test } from "node:test";
import assert from "node:assert/strict";
import { ago, band, fmtBytes, fmtDay, fmtDayShort, fmtInt, humanize, plural, actionLabel, plainProblem } from "./format.ts";
import { normaliseFactors } from "./factors.ts";
import { FIELDS, missingRequired, setColumn, setWord, startMapping, unmappedWords, guessDateFormat, columnSample } from "./mapping.ts";
import { messageFrom } from "./api.ts";
import type { Mapping, Preview } from "./types.ts";

const empty: Mapping = { column_map: {}, event_type_map: {}, outcome_map: {}, timezone: null, date_format: null };

test("a day is shown as written, never shifted by time zone", () => {
  assert.equal(fmtDay("2026-05-04"), "4 May 2026");
  assert.equal(fmtDay("2026-01-05T00:00:00Z"), "5 Jan 2026");
  assert.equal(fmtDayShort("2026-12-30"), "30 Dec");
  assert.equal(fmtDay(null), "none");
});

test("relative times", () => {
  const now = Date.parse("2026-05-04T12:00:00Z");
  assert.equal(ago("2026-05-04T11:59:40Z", now), "just now");
  assert.equal(ago("2026-05-04T11:57:00Z", now), "3 minutes ago");
  assert.equal(ago("2026-05-04T11:00:00Z", now), "1 hour ago");
  assert.equal(ago("2026-05-01T12:00:00Z", now), "3 days ago");
  assert.equal(ago(null, now), "never");
});

test("numbers and words", () => {
  assert.equal(fmtInt(124363), "124,363");
  assert.equal(fmtBytes(2048), "2.0 KB");
  assert.equal(plural(1, "alert"), "1 alert");
  assert.equal(plural(2, "alert"), "2 alerts");
  assert.equal(humanize("drive_edit_count"), "drive edit count");
  assert.equal(actionLabel("alert_locked"), "Lock requested");
  assert.equal(actionLabel("something_new"), "Something new");
});

test("risk bands follow the organisation's alert level", () => {
  assert.equal(band(98.5, 98), "high");
  assert.equal(band(92, 98), "watch");
  assert.equal(band(60, 98), "calm");
  assert.equal(band(null, 98), "calm");
});

test("drift factors become shares and a sentence", () => {
  const f = normaliseFactors([
    { feature: "drive_edit_count", group: "Drive editing", score: 3, value: 14, baseline: 6.11 },
    { feature: "total_events", group: "Overall", score: 1, value: 29, baseline: 20.83 }], "spike");
  assert.equal(f.length, 2);
  assert.equal(f[0].share, 0.75);
  assert.equal(f[0].text, "14 today, usually 6.1.");
  assert.equal(normaliseFactors([{ feature: "a_b", group: "G", score: 2, value: 3, baseline: 1 }], "drift")[0].text, "Recently 3 a day, before that 1.");
});

test("model factors keep their share", () => {
  const f = normaliseFactors([{ feature: "oauth_new_apps", group: "Third-party apps", signal: "spike", share: 0.45, value: 0.5, expected: 0, source: "model" }], "spike");
  assert.equal(f[0].source, "model");
  assert.equal(f[0].share, 0.45);
  assert.deepEqual(normaliseFactors(null, null), []);
});

test("choosing a column keeps one field per column", () => {
  let m = setColumn(empty, "user_id", "Employee");
  m = setColumn(m, "timestamp", "When");
  assert.deepEqual(missingRequired(m), ["Action"]);
  m = setColumn(m, "event_type", "Employee");           // taking Employee away from user_id
  assert.equal(m.column_map.user_id, undefined);
  assert.equal(m.column_map.event_type, "Employee");
  m = setColumn(m, "event_type", "");
  assert.equal(m.column_map.event_type, undefined);
  assert.equal(FIELDS.filter((x) => x.required).length, 3);
});

test("action words", () => {
  const p = { event_types: [{ word: "Teleport", rows: 3, maps_to: null, known: false, suggestion: null },
                             { word: "Sign in", rows: 9, maps_to: "logon", known: true, suggestion: null }] } as unknown as Preview;
  assert.deepEqual(unmappedWords(p, empty), ["Teleport"]);
  const m = setWord(empty, "Teleport", "logon");
  assert.deepEqual(unmappedWords(p, m), []);
  assert.deepEqual(setWord(m, "Teleport", "").event_type_map, {});
});

test("server errors become sentences", () => {
  assert.equal(messageFrom({ detail: "No such alert." }, 404), "No such alert.");
  assert.equal(messageFrom({ detail: [{ loc: ["body", "weight"], msg: "Input should be less than or equal to 1" }] }, 422),
    "weight: Input should be less than or equal to 1");
  assert.match(messageFrom(null, 500), /server had a problem/);
  assert.match(messageFrom(null, 429), /Too many attempts/);
});

test("file check wording becomes plain", () => {
  assert.equal(
    plainProblem("required column(s) not found: user_id (looked for a column called 'user_id'). The file has: ['action', 'ip']. Use column_map to say which column is which."),
    "Say which column holds: User. The columns in your file are: action, ip.");
  assert.equal(plainProblem("3 action word(s) are not ours yet. Map them with event_type_map (the file check offers a suggestion where it can)."),
    "3 action word(s) are not ours yet. Say what they mean below.");
  assert.equal(plainProblem("nothing to change"), "nothing to change");
});

test("times of day, hours and shares read as such", () => {
  const f = normaliseFactors([
    { feature: "first_logon_hour", group: "Sign-ins", score: 2, value: 9.03, baseline: 14.73 },
    { feature: "active_span_hours", group: "Overall", score: 1, value: 9.5, baseline: 6 },
    { feature: "offhours_event_share", group: "Overall", score: 1, value: 0.4, baseline: 0.05 }], "spike");
  assert.equal(f[0].text, "09:02 today, usually around 14:44.");
  assert.equal(f[1].text, "9.5 hours today, usually 6 hours.");
  assert.equal(f[2].text, "40% today, usually 5%.");
  const d = normaliseFactors([{ feature: "last_activity_hour", group: "Overall", score: 1, value: 22.5, baseline: 17 }], "drift");
  assert.equal(d[0].text, "Recently around 22:30, before that around 17:00.");
});

test("the first check fills missing columns and unknown words without overriding the server's choices", () => {
  const p = {
    columns: ["who", "when", "action", "ip"],
    mapping_used: { column_map: { user_id: "who" }, event_type_map: { login: "logon" }, outcome_map: {}, timezone: null, date_format: null },
    suggested_column_map: { user_id: "who", timestamp: "when", event_type: "action", ip_address: "who", device_id: "gone" },
    event_types: [
      { word: "login", rows: 5, maps_to: "logon", known: false, suggestion: "file_read" },
      { word: "grab", rows: 2, maps_to: null, known: false, suggestion: "file_download" },
      { word: "none", rows: 1, maps_to: null, known: false, suggestion: null },
    ],
  } as unknown as Preview;
  const m = startMapping(p);
  assert.deepEqual(m.column_map, { user_id: "who", timestamp: "when", event_type: "action" });
  assert.deepEqual(m.event_type_map, { login: "logon", grab: "file_download" });
  assert.deepEqual(p.mapping_used.column_map, { user_id: "who" }); // the input is left alone
});

test("a day-first or month-first date layout is guessed only when it is certain", () => {
  assert.equal(guessDateFormat(["02/03/2026 09:15", "25/03/2026 10:00"]), "%d/%m/%Y %H:%M");
  assert.equal(guessDateFormat(["03/02/2026 09:15:30", "03/25/2026 10:00:01"]), "%m/%d/%Y %H:%M:%S");
  assert.equal(guessDateFormat(["02/03/2026 09:15", "04/05/2026 10:00"]), null);   // could be either
  assert.equal(guessDateFormat(["25/03/2026 09:15", "03/25/2026 10:00"]), null);   // contradicts itself
  assert.equal(guessDateFormat(["2026-03-02 09:15:00"]), null);                      // the standard layout needs no guess
  assert.equal(guessDateFormat(["25-03-2026"]), "%d-%m-%Y");
});

test("one column is read out of the start of a CSV, with quotes and a BOM", () => {
  const text = '\uFEFFwho,when,note\r\na,"25/03/2026 09:15","x,y"\r\nb,26/03/2026 10:00,"he said ""hi"""\r\n';
  assert.deepEqual(columnSample(text, "when"), ["25/03/2026 09:15", "26/03/2026 10:00"]);
  assert.deepEqual(columnSample(text, "note"), ["x,y", 'he said "hi"']);
  assert.deepEqual(columnSample(text, "missing"), []);
});
