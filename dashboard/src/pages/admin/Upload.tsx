import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, Check, CheckCircle2, Download, FileSpreadsheet, Loader2, TriangleAlert, UploadCloud } from "lucide-react";
import { useOrg } from "@/context.tsx";
import { api } from "@/lib/api.ts";
import { cn } from "@/lib/cn.ts";
import { fmtBytes, fmtDay, fmtInt, plainProblem, plural } from "@/lib/format.ts";
import { FIELDS, columnSample, guessDateFormat, missingRequired, setColumn, setWord, startMapping, unmappedWords } from "@/lib/mapping.ts";
import type { Mapping, Preview, ScoreRun, Templates, Upload } from "@/lib/types.ts";
import { BackLink, Button, Card, CardHeader, Input, InfoNote, LinkButton, PageHeader, Select, TableWrap, Toggle, td, th, useAction, useLoad } from "@/components/ui.tsx";

const DATE_FORMATS = [
  { v: "", label: "Standard (2026-03-02 09:15:00)" },
  { v: "%d/%m/%Y %H:%M", label: "Day/month/year (02/03/2026 09:15)" },
  { v: "%d/%m/%Y %H:%M:%S", label: "Day/month/year with seconds (02/03/2026 09:15:30)" },
  { v: "%m/%d/%Y %H:%M", label: "Month/day/year (03/02/2026 09:15)" },
  { v: "%m/%d/%Y %H:%M:%S", label: "Month/day/year with seconds (03/02/2026 09:15:30)" },
  { v: "%d-%m-%Y %H:%M:%S", label: "Day-month-year (02-03-2026 09:15:30)" },
];

const MAX_BYTES = 200 * 1024 * 1024;

const form = (file: File, m: Mapping | null) => {
  const fd = new FormData();
  fd.append("file", file);
  if (m) {
    fd.append("column_map", JSON.stringify(m.column_map));
    fd.append("event_type_map", JSON.stringify(m.event_type_map));
    fd.append("outcome_map", JSON.stringify(m.outcome_map));
    if (m.timezone) fd.append("timezone", m.timezone);
    if (m.date_format) fd.append("date_format", m.date_format);
  }
  return fd;
};

function Stepper({ step }: { step: 1 | 2 | 3 }) {
  const items = ["Choose a file", "Check the columns", "Upload and score"];
  return (
    <ol className="mb-6 flex flex-wrap items-center gap-x-2 gap-y-2" aria-label="Steps">
      {items.map((label, i) => {
        const n = i + 1, done = step > n, cur = step === n;
        return (
          <li key={label} aria-current={cur ? "step" : undefined} className="flex items-center gap-2">
            <span className={cn("flex h-6 w-6 items-center justify-center rounded-full text-xs font-semibold", done ? "bg-teal-600 text-white" : cur ? "bg-slate-900 text-white" : "bg-slate-200 text-slate-600")}>{done ? <Check className="h-3.5 w-3.5" /> : n}</span>
            <span className={cn("text-sm", cur ? "font-semibold text-slate-900" : "text-slate-500")}>{label}</span>
            {n < 3 && <span className="mx-1 hidden h-px w-8 bg-slate-300 sm:block" />}
          </li>
        );
      })}
    </ol>
  );
}

export function UploadPage() {
  const { refresh } = useOrg();
  const tpl = useLoad(() => api.get<Templates>("/templates"), []);
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [drag, setDrag] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [mapping, setMapping] = useState<Mapping | null>(null);
  const [remember, setRemember] = useState(true);
  const [upload, setUpload] = useState<Upload | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const checkedKey = useRef("");
  const check = useAction();
  const send = useAction();
  const step: 1 | 2 | 3 = upload ? 3 : preview ? 2 : 1;

  const runCheck = useCallback(async (f: File, m: Mapping | null) => {
    const p = await check.run(() => api.upload<Preview>("/uploads/preview", form(f, m)));
    if (!p) return;
    setPreview(p);
    if (m) { checkedKey.current = JSON.stringify(m); return; }
    const start = startMapping(p);
    // day/month or month/day is read from the file itself when the values make it certain
    const tsCol = start.column_map.timestamp;
    if (tsCol && !start.date_format) {
      const head = await f.slice(0, 1_000_000).text().catch(() => "");
      const guess = guessDateFormat(columnSample(head, tsCol));
      if (guess) start.date_format = guess;
    }
    checkedKey.current = JSON.stringify(start);
    setMapping(start);
    // the guesses may differ from what the server used for this first check, so look again with them
    if (JSON.stringify(start) !== JSON.stringify(p.mapping_used)) {
      const again = await api.upload<Preview>("/uploads/preview", form(f, start)).catch(() => null);
      if (again) setPreview(again);
    }
  }, [check]);

  function choose(f: File | null | undefined) {
    if (!f) return;
    setFileError(null);
    if (!/\.(csv|txt)$/i.test(f.name) && !f.type.includes("csv")) { setFileError("That is not a CSV file. Export your activity log as CSV and try again."); return; }
    if (f.size === 0) { setFileError("That file is empty."); return; }
    if (f.size > MAX_BYTES) { setFileError(`That file is ${fmtBytes(f.size)}. The limit is ${fmtBytes(MAX_BYTES)}. Split it by date and upload the parts one after another.`); return; }
    setFile(f); setPreview(null); setMapping(null);
    void runCheck(f, null);
  }

  // the numbers on screen describe the last check; when the choices change, check again by itself
  const stale = !!mapping && JSON.stringify(mapping) !== checkedKey.current;
  useEffect(() => {
    if (!file || !mapping || !preview || upload || !stale) return;
    const t = setTimeout(() => { void runCheck(file, mapping); }, 700);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mapping, stale]);

  async function doUpload() {
    if (!file || !mapping) return;
    if (remember) { const saved = await send.run(() => api.put("/mapping", mapping)); if (!saved) return; }
    const up = await send.run(() => api.upload<Upload>("/uploads", form(file, mapping)));
    if (up) setUpload(up);
  }

  useEffect(() => {
    if (!upload) return;
    const finished = !["queued", "processing"].includes(upload.status) && !["queued", "running"].includes(upload.scoring_status);
    if (finished) { refresh(); return; }
    const t = setTimeout(() => { api.get<Upload>(`/uploads/${upload.id}`).then(setUpload).catch(() => undefined); }, 1000);
    return () => clearTimeout(t);
  }, [upload, refresh]);

  const reset = () => { setFile(null); setPreview(null); setMapping(null); setUpload(null); setFileError(null); check.clear(); send.clear(); };

  return (
    <>
      <BackLink to="/data-sources">Data sources</BackLink>
      <PageHeader title="Upload activity" subtitle="Check the file first. Nothing is saved until you press Upload." />
      <Stepper step={step} />

      {step === 1 && (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
          <div>
            <div
              onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
              onDrop={(e) => { e.preventDefault(); setDrag(false); choose(e.dataTransfer.files?.[0]); }}
              className={cn("flex flex-col items-center rounded-xl border-2 border-dashed bg-white px-6 py-14 text-center transition-colors", drag ? "border-teal-500 bg-teal-50/50" : "border-slate-300")}>
              {check.busy ? (
                <><Loader2 className="h-10 w-10 animate-spin text-teal-600" /><p className="mt-4 text-sm font-medium text-slate-900">Checking {file?.name}</p><p className="mt-1 text-xs text-slate-500">Reading the first rows. Nothing is saved yet.</p></>
              ) : (
                <>
                  <div className="flex h-14 w-14 items-center justify-center rounded-full bg-teal-50 text-teal-600"><UploadCloud className="h-7 w-7" /></div>
                  <p className="mt-4 text-base font-semibold text-slate-900">Drop your activity log here</p>
                  <p className="mt-1 text-sm text-slate-500">A CSV with one row per thing a user did: who, when, what.</p>
                  <input ref={inputRef} id="activity-file" type="file" accept=".csv,text/csv,.txt" className="sr-only" onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }} />
                  <Button className="mt-5" size="lg" icon={FileSpreadsheet} onClick={() => inputRef.current?.click()}>Choose a CSV file</Button>
                </>
              )}
            </div>
            {fileError && <InfoNote tone="red" icon={TriangleAlert} className="mt-4">{fileError}</InfoNote>}
            {check.error && <InfoNote tone="red" icon={TriangleAlert} className="mt-4"><b>The file could not be checked.</b><p className="mt-1">{plainProblem(check.error)}</p></InfoNote>}
          </div>
          <Card className="h-fit p-5">
            <h2 className="text-sm font-semibold text-slate-900">What the file needs</h2>
            {tpl.data ? (
              <div className="mt-2 space-y-3 text-sm text-slate-600">
                <p>Three things per row: <b className="text-slate-800">{tpl.data.required_columns.join(", ")}</b>.</p>
                <p>Optional: {tpl.data.optional_columns.join(", ")}.</p>
                <p>{tpl.data.timestamps}</p>
                <InfoNote tone="amber">{tpl.data.never_send}</InfoNote>
                <div className="flex flex-wrap gap-2 pt-1">
                  {Object.entries(tpl.data.samples).filter(([k]) => k !== "users").map(([k, s]) => (
                    <Button key={k} size="sm" variant="secondary" icon={Download} onClick={() => void api.download(s.url.replace(/^\/api/, ""), `${k}-sample.csv`)}>{k === "workspace" ? "Workspace-style sample" : k === "cert" ? "CERT-style sample" : `${k} sample`}</Button>
                  ))}
                </div>
              </div>
            ) : <p className="mt-2 text-sm text-slate-500">Loading…</p>}
          </Card>
        </div>
      )}

      {step === 2 && preview && mapping && file && (
        <Review file={file} preview={preview} mapping={mapping} setMapping={setMapping} eventTypes={tpl.data?.event_types ?? []}
          checking={check.busy || stale} checkError={check.error} remember={remember} setRemember={setRemember}
          onUpload={doUpload} sending={send.busy} sendError={send.error} back={reset} />
      )}

      {step === 3 && upload && <Result upload={upload} onAnother={reset} />}
    </>
  );
}

function Review(props: {
  file: File; preview: Preview; mapping: Mapping; setMapping: (m: Mapping) => void; eventTypes: string[]; checking: boolean;
  checkError: string | null; remember: boolean; setRemember: (b: boolean) => void; onUpload: () => void; sending: boolean; sendError: string | null; back: () => void;
}) {
  const { preview: p, mapping: m, setMapping } = props;
  const missing = missingRequired(m);
  const stillUnknown = unmappedWords(p, m);
  const fmtChoice = DATE_FORMATS.some((d) => d.v === (m.date_format ?? "")) ? (m.date_format ?? "") : "custom";
  const canUpload = missing.length === 0 && p.would_accept > 0 && !props.sending && !props.checking;
  const tone = p.would_reject > 0 ? "text-amber-600" : "text-slate-900";
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div className="space-y-6">
        <Card className="p-5">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-teal-50 text-teal-600"><FileSpreadsheet className="h-5 w-5" /></div>
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-slate-900">{props.file.name}</p>
              <p className="text-xs text-slate-500">{fmtBytes(props.file.size)} · {p.rows_total_known ? `${fmtInt(p.rows_checked)} rows checked` : `first ${fmtInt(p.rows_checked)} rows checked`}{p.users > 0 && ` · ${plural(p.users, "user")}, ${fmtDay(p.first_event)} to ${fmtDay(p.last_event)}`}</p>
            </div>
          </div>
          <div className="mt-4 space-y-2">
            {p.problems.map((x) => <InfoNote key={x} tone="red" icon={TriangleAlert}><b>Fix this first.</b> {plainProblem(x)}</InfoNote>)}
            {p.warnings.map((x) => <InfoNote key={x} tone="amber" icon={TriangleAlert}>{plainProblem(x)}</InfoNote>)}
                        {p.problems.length === 0 && missing.length === 0 && p.would_accept > 0 && <InfoNote tone="green" icon={CheckCircle2}>Columns found automatically. Look them over, then upload.</InfoNote>}
          </div>
        </Card>

        <Card>
          <CardHeader title="Which column is which?" subtitle="We matched your headers to the fields below. Change any that look wrong." />
          <div className="grid gap-x-6 gap-y-4 px-5 pb-5 sm:grid-cols-2">
            {FIELDS.map((f) => {
              const has = !!m.column_map[f.key];
              return (
                <div key={f.key}>
                  <label htmlFor={`col-${f.key}`} className="text-sm font-medium text-slate-800">{f.label}{f.required && <span className="text-red-500"> *</span>}</label>
                  <p className="mb-1 text-xs text-slate-500">{f.hint}{f.required ? "" : " Optional."}</p>
                  <Select id={`col-${f.key}`} value={m.column_map[f.key] ?? ""} onChange={(e) => setMapping(setColumn(m, f.key, e.target.value))} className={cn(f.required && !has && "border-amber-400")}>
                    <option value="">{f.required ? "Choose a column" : "Not in my file"}</option>
                    {p.columns.map((c) => <option key={c} value={c}>{c}</option>)}
                  </Select>
                </div>
              );
            })}
          </div>
          {p.ignored_columns.length > 0 && <p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">Not used and never stored: {p.ignored_columns.join(", ")}.</p>}
        </Card>

        <Card>
          <CardHeader title="Times" subtitle="Dates like 02/03/2026 mean different days in different countries, so choose the layout." />
          <div className="grid gap-4 px-5 pb-5 sm:grid-cols-2">
            <div>
              <label htmlFor="fmt" className="text-sm font-medium text-slate-800">Layout of the time column</label>
              <Select id="fmt" className="mt-1" value={fmtChoice} onChange={(e) => setMapping({ ...m, date_format: e.target.value === "custom" ? "%d/%m/%Y" : e.target.value || null })}>
                {DATE_FORMATS.map((d) => <option key={d.v} value={d.v}>{d.label}</option>)}
                <option value="custom">Another layout</option>
              </Select>
              {fmtChoice === "custom" && <Input aria-label="Layout code" className="mt-2" placeholder="%d/%m/%Y %H:%M" value={m.date_format ?? ""} onChange={(e) => setMapping({ ...m, date_format: e.target.value || null })} />}
            </div>
            <div>
              <label htmlFor="tz" className="text-sm font-medium text-slate-800">Time zone</label>
              <Input id="tz" className="mt-1" placeholder="Asia/Kolkata" value={m.timezone ?? ""} onChange={(e) => setMapping({ ...m, timezone: e.target.value || null })} />
              <p className="mt-1 text-xs text-slate-500">Used for times that do not say their own.</p>
            </div>
          </div>
        </Card>

        {p.event_types.length > 0 && (
          <Card>
            <CardHeader title="What do your action words mean?" subtitle="Each word in your action column is matched to something Drift Mining understands. Rows with no match are refused." />
            {stillUnknown.length > 0 && <div className="px-5 pb-3"><InfoNote tone="amber" icon={TriangleAlert}><b>{plural(stillUnknown.length, "word")} without a meaning.</b> Choose one for each, or those rows will be refused.</InfoNote></div>}
            <TableWrap min={480}>
              <thead><tr><th className={th}>Your word</th><th className={`${th} text-right`}>Rows</th><th className={th}>Means</th></tr></thead>
              <tbody>
                {p.event_types.map((e) => {
                  const chosen = m.event_type_map[e.word] ?? "";
                  return (
                    <tr key={e.word}>
                      <td className={`${td} font-medium text-slate-900`}>{e.word}</td>
                      <td className={`${td} text-right tabular-nums`}>{fmtInt(e.rows)}</td>
                      <td className={td}>
                        <label className="sr-only" htmlFor={`w-${e.word}`}>Meaning of {e.word}</label>
                        <Select id={`w-${e.word}`} className="max-w-64" value={chosen} onChange={(ev) => setMapping(setWord(m, e.word, ev.target.value))}>
                          <option value="">{e.known ? `${e.maps_to} (known)` : "Refuse these rows"}</option>
                          {props.eventTypes.map((t) => <option key={t} value={t}>{t}</option>)}
                        </Select>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </TableWrap>
            {p.more_event_types > 0 && <p className="px-5 py-3 text-xs text-slate-500">{plural(p.more_event_types, "more rare word")} not listed. They will be re-checked after you choose the main ones.</p>}
          </Card>
        )}
      </div>

      <aside className="lg:sticky lg:top-20 lg:self-start">
        <Card className="p-5" aria-live="polite">
          <div className="flex items-center justify-between"><h2 className="text-sm font-semibold text-slate-900">What would happen</h2>{props.checking && <span className="flex items-center gap-1.5 text-xs text-slate-500"><Loader2 className="h-3.5 w-3.5 animate-spin" />Checking</span>}</div>
          <dl className={cn("mt-3 space-y-2 text-sm transition-opacity", props.checking && "opacity-50")}>
            <div className="flex justify-between"><dt className="text-slate-600">Would be saved</dt><dd className="font-semibold tabular-nums text-slate-900">{fmtInt(p.would_accept)}</dd></div>
            <div className="flex justify-between"><dt className="text-slate-600">Repeats, skipped</dt><dd className="font-semibold tabular-nums text-slate-900">{fmtInt(p.would_skip_as_repeats)}</dd></div>
            <div className="flex justify-between"><dt className="text-slate-600">Refused</dt><dd className={cn("font-semibold tabular-nums", tone)}>{fmtInt(p.would_reject)}</dd></div>
          </dl>
          {Object.keys(p.reject_reasons).length > 0 && (
            <ul className="mt-3 space-y-1 border-t border-slate-100 pt-3 text-xs text-slate-600">{Object.entries(p.reject_reasons).map(([r, n]) => <li key={r}>{fmtInt(n)} rows: {plainProblem(r)}</li>)}</ul>
          )}
          {props.checkError && <InfoNote tone="red" className="mt-3">{props.checkError}</InfoNote>}
          <div className="mt-4 border-t border-slate-100 pt-4">
            <div className="flex items-start justify-between gap-3">
              <div><p className="text-sm font-medium text-slate-800">Remember these choices</p><p className="text-xs text-slate-500">Later files with the same columns need no setup.</p></div>
              <Toggle checked={props.remember} onChange={props.setRemember} label="Remember these choices" />
            </div>
          </div>
          {props.sendError && <InfoNote tone="red" className="mt-3"><b>Not uploaded.</b> {props.sendError}</InfoNote>}
          <Button className="mt-4 w-full" size="lg" disabled={!canUpload} busy={props.sending} onClick={props.onUpload} icon={UploadCloud}>Upload and score</Button>
          {!canUpload && !props.sending && <p className="mt-2 text-xs text-slate-500">{missing.length ? `Choose a column for: ${missing.join(", ")}.` : props.checking ? "Checking your choices…" : p.would_accept === 0 ? "No row would be saved. Fix what is listed and the file is checked again." : ""}</p>}
          <button onClick={props.back} className="mt-3 flex w-full items-center justify-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900"><ArrowLeft className="h-3.5 w-3.5" />Choose another file</button>
        </Card>
        {p.sample.length > 0 && (
          <Card className="mt-4 overflow-hidden">
            <details>
              <summary className="cursor-pointer px-5 py-3 text-sm font-medium text-slate-800">First rows as they would be stored</summary>
              <TableWrap min={520} className="border-t border-slate-100">
                <thead><tr>{Object.keys(p.sample[0]).map((k) => <th key={k} className={th}>{k}</th>)}</tr></thead>
                <tbody>{p.sample.slice(0, 5).map((r, i) => <tr key={i}>{Object.values(r).map((v, j) => <td key={j} className={`${td} whitespace-nowrap font-mono text-xs`}>{typeof v === "object" ? JSON.stringify(v) : String(v ?? "")}</td>)}</tr>)}</tbody>
              </TableWrap>
            </details>
          </Card>
        )}
      </aside>
    </div>
  );
}

function Result({ upload: u, onAnother }: { upload: Upload; onAnother: () => void }) {
  const nav = useNavigate();
  const saving = ["queued", "processing"].includes(u.status);
  const scoring = !saving && ["queued", "running"].includes(u.scoring_status);
  const failed = u.status === "failed" || u.status === "interrupted";
  const done = !saving && !scoring && !failed;
  const runs = useLoad(() => (done && u.score_run_id ? api.get<ScoreRun[]>("/scoring/runs") : Promise.resolve([] as ScoreRun[])), [done, u.score_run_id]);
  const run = runs.data?.find((r) => r.id === u.score_run_id);
  const newAlerts = run?.alerts_created ?? 0;
  const stages = [
    { label: "Saving your activity", state: saving ? "now" : failed ? "fail" : "done", detail: saving ? `${fmtInt(u.rows_read)} rows read so far` : `${fmtInt(u.accepted)} saved` },
    { label: "Scoring everyone", state: saving ? "wait" : scoring ? "now" : failed ? "wait" : "done", detail: scoring ? "Working out each person's risk" : done ? (["none", "skipped"].includes(u.scoring_status) ? "Skipped" : u.scoring_status === "error" ? "Failed" : "Finished") : "" },
  ] as const;
  return (
    <Card className="mx-auto max-w-2xl p-6" aria-live="polite">
      <ul className="space-y-4">
        {stages.map((s) => (
          <li key={s.label} className="flex items-center gap-3">
            <span className={cn("flex h-7 w-7 items-center justify-center rounded-full", s.state === "done" ? "bg-emerald-100 text-emerald-700" : s.state === "now" ? "bg-teal-100 text-teal-700" : s.state === "fail" ? "bg-red-100 text-red-700" : "bg-slate-100 text-slate-400")}>
              {s.state === "done" ? <Check className="h-4 w-4" /> : s.state === "now" ? <Loader2 className="h-4 w-4 animate-spin" /> : s.state === "fail" ? <TriangleAlert className="h-4 w-4" /> : <span className="h-1.5 w-1.5 rounded-full bg-slate-300" />}
            </span>
            <div><p className="text-sm font-medium text-slate-900">{s.label}</p>{s.detail && <p className="text-xs text-slate-500">{s.detail}</p>}</div>
          </li>
        ))}
      </ul>
      {saving && <p className="mt-5 text-xs text-slate-500">You can leave this page. It carries on, and the result is in Data sources.</p>}
      {failed && <InfoNote tone="red" className="mt-5"><b>{u.status === "interrupted" ? "The upload was interrupted." : "The upload stopped."}</b> {u.note ?? "Something went wrong."} {fmtInt(u.accepted)} events were saved before it stopped. Uploading the file again adds only what is missing.</InfoNote>}
      {done && (
        <div className="mt-6 border-t border-slate-100 pt-5">
          <p className="text-base font-semibold text-slate-900">{newAlerts > 0 ? `${plural(newAlerts, "new alert")} to review` : "Done. No new alerts"}</p>
          <p className="mt-1 text-sm text-slate-600">{fmtInt(u.accepted)} events saved, {fmtInt(u.duplicates)} repeats skipped, {fmtInt(u.rejected)} refused.{u.note ? ` ${u.note}` : ""}</p>
          {run?.note && <p className="mt-1 text-sm text-slate-600">{run.note}</p>}
          <div className="mt-5 flex flex-wrap gap-2">
            {newAlerts > 0 ? <Button size="lg" onClick={() => nav("/alerts?status=open")}>Review {newAlerts} new {newAlerts === 1 ? "alert" : "alerts"}</Button> : <LinkButton to="/" variant="primary" size="lg">Go to overview</LinkButton>}
            <Button variant="secondary" size="lg" onClick={onAnother}>Upload another file</Button>
            {u.rejected > 0 && u.stored_rejections > 0 && <Button variant="secondary" size="lg" icon={Download} onClick={() => void api.download(`/uploads/${u.id}/rejected.csv`, `upload-${u.id}-refused.csv`)}>Download refused rows</Button>}
            <Link to="/data-sources" className="inline-flex h-11 items-center px-2 text-sm font-medium text-slate-600 hover:text-slate-900">Upload history</Link>
          </div>
        </div>
      )}
    </Card>
  );
}
