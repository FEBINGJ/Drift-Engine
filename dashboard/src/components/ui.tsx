import { useCallback, useEffect, useRef, useState, type ButtonHTMLAttributes, type HTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ArrowDown, ArrowLeft, ArrowUp, ArrowUpDown, Check, ChevronLeft, ChevronRight, Copy, Info, Loader2, SearchX, X, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/cn.ts";
import { band, type Band } from "@/lib/format.ts";
import type { AlertStatus } from "@/lib/types.ts";

/* ---------------- Loading data and running actions ---------------- */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const latest = useRef(0);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(fn, deps);
  useEffect(() => {
    const id = ++latest.current;
    setLoading(true);
    run().then((d) => { if (id === latest.current) { setData(d); setError(null); } })
      .catch((e: Error) => { if (id === latest.current) setError(e.message); })
      .finally(() => { if (id === latest.current) setLoading(false); });
  }, [run, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload };
}

/** Runs an action and tracks busy and error, so every button behaves the same. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async <T,>(fn: () => Promise<T>): Promise<T | undefined> => {
    setBusy(true); setError(null);
    try { return await fn(); } catch (e) { setError((e as Error).message); return undefined; } finally { setBusy(false); }
  }, []);
  return { busy, error, run, clear: () => setError(null) };
}

export function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

/* ---------------- Button ---------------- */
type BtnVariant = "primary" | "secondary" | "ghost" | "danger" | "success" | "warning";
const btnVariants: Record<BtnVariant, string> = {
  primary: "bg-teal-600 text-white hover:bg-teal-700 shadow-sm shadow-teal-900/10 disabled:bg-teal-600/50",
  secondary: "bg-white text-slate-700 border border-slate-200 hover:bg-slate-50 hover:border-slate-300 shadow-sm shadow-slate-900/5 disabled:text-slate-400",
  ghost: "text-slate-600 hover:bg-slate-100 hover:text-slate-900 disabled:text-slate-400",
  danger: "bg-red-600 text-white hover:bg-red-700 shadow-sm disabled:bg-red-600/50",
  success: "bg-emerald-600 text-white hover:bg-emerald-700 shadow-sm disabled:bg-emerald-600/50",
  warning: "bg-amber-500 text-white hover:bg-amber-600 shadow-sm disabled:bg-amber-500/50",
};
export function Button({ variant = "primary", size = "md", icon: Icon, busy, className, children, disabled, ...p }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: BtnVariant; size?: "sm" | "md" | "lg"; icon?: LucideIcon; busy?: boolean }) {
  return (
    <button {...p} disabled={disabled || busy} className={cn(
      "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500/40 disabled:cursor-not-allowed whitespace-nowrap",
      size === "sm" ? "h-8 px-3 text-xs" : size === "lg" ? "h-11 px-5 text-sm" : "h-9 px-3.5 text-sm", btnVariants[variant], className)}>
      {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : Icon && <Icon className={size === "sm" ? "h-3.5 w-3.5" : "h-4 w-4"} />}
      {children}
    </button>
  );
}

/** A link that looks like a button. */
export function LinkButton({ to, variant = "secondary", size = "md", icon: Icon, children, className }: { to: string; variant?: BtnVariant; size?: "sm" | "md" | "lg"; icon?: LucideIcon; children: ReactNode; className?: string }) {
  return (
    <Link to={to} className={cn(
      "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500/40 whitespace-nowrap",
      size === "sm" ? "h-8 px-3 text-xs" : size === "lg" ? "h-11 px-5 text-sm" : "h-9 px-3.5 text-sm", btnVariants[variant], className)}>
      {Icon && <Icon className={size === "sm" ? "h-3.5 w-3.5" : "h-4 w-4"} />}
      {children}
    </Link>
  );
}

/* ---------------- Card ---------------- */
export function Card({ className, children, ...p }: { className?: string; children: ReactNode } & HTMLAttributes<HTMLDivElement>) {
  return <div {...p} className={cn("rounded-xl border border-slate-200/80 bg-white shadow-[0_1px_2px_rgba(15,23,42,0.04)]", className)}>{children}</div>;
}
export function CardHeader({ title, subtitle, action, icon: Icon, className }: { title: ReactNode; subtitle?: ReactNode; action?: ReactNode; icon?: LucideIcon; className?: string }) {
  return (
    <div className={cn("flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 px-5 py-4", className)}>
      <div className="flex min-w-0 items-start gap-3">
        {Icon && <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600"><Icon className="h-4 w-4" /></div>}
        <div className="min-w-0">
          <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
          {subtitle && <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p>}
        </div>
      </div>
      {action}
    </div>
  );
}

/* ---------------- Badges ---------------- */
export type Tone = "green" | "amber" | "red" | "blue" | "grey" | "teal" | "indigo" | "violet";
const toneCls: Record<Tone, string> = {
  green: "bg-emerald-50 text-emerald-700 ring-emerald-600/20", amber: "bg-amber-50 text-amber-700 ring-amber-600/20",
  red: "bg-red-50 text-red-700 ring-red-600/20", blue: "bg-blue-50 text-blue-700 ring-blue-600/20",
  grey: "bg-slate-100 text-slate-600 ring-slate-500/20", teal: "bg-teal-50 text-teal-700 ring-teal-600/20",
  indigo: "bg-indigo-50 text-indigo-700 ring-indigo-600/20", violet: "bg-violet-50 text-violet-700 ring-violet-600/20",
};
const dotCls: Record<Tone, string> = {
  green: "bg-emerald-500", amber: "bg-amber-500", red: "bg-red-500", blue: "bg-blue-500", grey: "bg-slate-400", teal: "bg-teal-500", indigo: "bg-indigo-500", violet: "bg-violet-500",
};
export function Badge({ tone = "grey", children, dot, className }: { tone?: Tone; children: ReactNode; dot?: boolean; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset", toneCls[tone], className)}>
      {dot && <span className={cn("h-1.5 w-1.5 rounded-full", dotCls[tone])} />}
      {children}
    </span>
  );
}

/* Risk is a percentile of the organisation's own users, so the bands are set against its alert level, not fixed numbers. */
export const bandStyle: Record<Band, { label: string; tone: Tone; chip: string; bar: string; hex: string }> = {
  high: { label: "High", tone: "red", chip: "bg-red-50 text-red-700 ring-red-600/20", bar: "bg-red-500", hex: "#ef4444" },
  watch: { label: "Elevated", tone: "amber", chip: "bg-amber-50 text-amber-700 ring-amber-600/20", bar: "bg-amber-500", hex: "#f59e0b" },
  calm: { label: "Normal", tone: "green", chip: "bg-emerald-50 text-emerald-700 ring-emerald-600/20", bar: "bg-emerald-500", hex: "#10b981" },
};
export function RiskBadge({ risk, threshold }: { risk: number | null | undefined; threshold: number }) {
  const s = bandStyle[band(risk, threshold)];
  return <Badge tone={s.tone} dot>{s.label}</Badge>;
}
export function RiskScore({ risk, threshold, showBar = false }: { risk: number | null | undefined; threshold: number; showBar?: boolean }) {
  if (risk == null) return <span className="text-slate-400">no score</span>;
  const s = bandStyle[band(risk, threshold)];
  return (
    <div className="flex items-center gap-2">
      <span className={cn("inline-flex h-7 min-w-[2.5rem] items-center justify-center rounded-md px-1.5 text-sm font-semibold tabular-nums ring-1 ring-inset", s.chip)}>{Math.round(risk)}</span>
      {showBar && <div className="hidden h-1.5 w-16 overflow-hidden rounded-full bg-slate-100 sm:block"><div className={cn("h-full rounded-full", s.bar)} style={{ width: `${Math.min(100, risk)}%` }} /></div>}
    </div>
  );
}

export const STATUS: Record<AlertStatus, { label: string; tone: Tone }> = {
  open: { label: "Needs a decision", tone: "blue" },
  safe: { label: "Safe", tone: "green" },
  suspicious: { label: "Suspicious", tone: "amber" },
  locked: { label: "Lock requested", tone: "violet" },
};
export function StatusBadge({ status }: { status: AlertStatus }) {
  const s = STATUS[status];
  return <Badge tone={s.tone} dot>{s.label}</Badge>;
}

/* ---------------- Form controls ---------------- */
export function Field({ label, error, hint, children, required, className }: { label: string; error?: string; hint?: ReactNode; children: ReactNode; required?: boolean; className?: string }) {
  return (
    <label className={cn("block", className)}>
      <span className="mb-1.5 block text-xs font-medium text-slate-700">{label}{required && <span className="text-red-500"> *</span>}</span>
      {children}
      {error ? <span className="mt-1 block text-xs text-red-600">{error}</span> : hint ? <span className="mt-1 block text-xs text-slate-500">{hint}</span> : null}
    </label>
  );
}
const ctl = "w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 placeholder:text-slate-400 shadow-sm shadow-slate-900/[0.02] transition focus:border-teal-500 focus:outline-none focus:ring-2 focus:ring-teal-500/20 disabled:bg-slate-50 disabled:text-slate-500";
export function Input({ className, invalid, ...p }: InputHTMLAttributes<HTMLInputElement> & { invalid?: boolean }) {
  return <input {...p} className={cn(ctl, "h-9", invalid && "border-red-400 focus:border-red-500 focus:ring-red-500/20", className)} />;
}
export function Select({ className, children, ...p }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...p} className={cn(ctl, "h-9 cursor-pointer pr-8", className)}>{children}</select>;
}
export function Textarea({ className, ...p }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...p} className={cn(ctl, "min-h-[80px] py-2", className)} />;
}
export function Toggle({ checked, onChange, disabled, label }: { checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
      className={cn("relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500/40 disabled:opacity-50", checked ? "bg-teal-600" : "bg-slate-300")}>
      <span className={cn("inline-block h-4 w-4 transform rounded-full bg-white shadow transition", checked ? "translate-x-[18px]" : "translate-x-0.5")} />
    </button>
  );
}

/* ---------------- Modal ---------------- */
export function Modal({ open, onClose, title, subtitle, children, footer, size = "md", icon: Icon, tone = "teal" }:
  { open: boolean; onClose: () => void; title: ReactNode; subtitle?: ReactNode; children: ReactNode; footer?: ReactNode; size?: "sm" | "md" | "lg"; icon?: LucideIcon; tone?: "teal" | "red" | "amber" | "green" }) {
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [open, onClose]);
  if (!open) return null;
  const iconTone = { teal: "bg-teal-50 text-teal-600", red: "bg-red-50 text-red-600", amber: "bg-amber-50 text-amber-600", green: "bg-emerald-50 text-emerald-600" }[tone];
  return (
    <div className="fixed inset-0 z-[60] flex items-end justify-center sm:items-center sm:p-4" role="dialog" aria-modal="true">
      <div className="absolute inset-0 animate-fade-in bg-slate-900/40 backdrop-blur-[2px]" onClick={onClose} />
      <div className={cn("relative flex max-h-[92vh] w-full animate-fade-in flex-col rounded-t-2xl bg-white shadow-2xl sm:rounded-2xl", { sm: "sm:max-w-md", md: "sm:max-w-lg", lg: "sm:max-w-2xl" }[size])}>
        <div className="flex items-start gap-3 border-b border-slate-100 px-5 py-4">
          {Icon && <div className={cn("flex h-9 w-9 shrink-0 items-center justify-center rounded-lg", iconTone)}><Icon className="h-5 w-5" /></div>}
          <div className="min-w-0 flex-1">
            <h2 className="text-base font-semibold text-slate-900">{title}</h2>
            {subtitle && <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>}
          </div>
          <button onClick={onClose} className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600" aria-label="Close"><X className="h-5 w-5" /></button>
        </div>
        <div className="scrollbar-thin overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 rounded-b-2xl border-t border-slate-100 bg-slate-50/60 px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

/* ---------------- KPI card and page header ---------------- */
export function KpiCard({ icon: Icon, label, value, sub, tone = "teal", to }: { icon: LucideIcon; label: string; value: ReactNode; sub?: ReactNode; tone?: "teal" | "red" | "amber" | "indigo" | "blue" | "green" | "violet"; to?: string }) {
  const tones = { teal: "bg-teal-50 text-teal-600", red: "bg-red-50 text-red-600", amber: "bg-amber-50 text-amber-600", indigo: "bg-indigo-50 text-indigo-600", blue: "bg-blue-50 text-blue-600", green: "bg-emerald-50 text-emerald-600", violet: "bg-violet-50 text-violet-600" };
  const body = (
    <Card className={cn("h-full p-4 sm:p-5", to && "transition hover:border-slate-300 hover:shadow-md")}>
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs font-medium text-slate-500">{label}</p>
        <div className={cn("flex h-9 w-9 shrink-0 items-center justify-center rounded-lg", tones[tone])}><Icon className="h-[18px] w-[18px]" /></div>
      </div>
      <p className="mt-1 text-2xl font-semibold tracking-tight text-slate-900 tabular-nums">{value}</p>
      {sub && <p className="mt-2 text-xs text-slate-500">{sub}</p>}
    </Card>
  );
  return to ? <Link to={to} className="block focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500/40 rounded-xl">{body}</Link> : body;
}

export function PageHeader({ title, subtitle, actions, meta }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; meta?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight text-slate-900 sm:text-2xl">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
        {meta && <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-slate-500">{meta}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
export function BackLink({ to, children }: { to: string; children: ReactNode }) {
  return <Link to={to} className="mb-4 inline-flex items-center gap-2 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" />{children}</Link>;
}

/* ---------------- States ---------------- */
export function EmptyState({ icon: Icon = SearchX, title, body, action }: { icon?: LucideIcon; title: string; body?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-full bg-slate-100 text-slate-400"><Icon className="h-6 w-6" /></div>
      <p className="mt-3 text-sm font-semibold text-slate-800">{title}</p>
      {body && <p className="mt-1 max-w-sm text-sm text-slate-500">{body}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
export function Skeleton({ className }: { className?: string }) { return <div className={cn("animate-pulse rounded-md bg-slate-200/70", className)} />; }
export function PageSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading">
      <div className="space-y-2"><Skeleton className="h-7 w-64" /><Skeleton className="h-4 w-96 max-w-full" /></div>
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-28 rounded-xl" />)}</div>
      <Skeleton className="h-72 rounded-xl" />
    </div>
  );
}
export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <Card className="mx-auto mt-6 max-w-lg">
      <EmptyState icon={AlertTriangle} title="This page could not load" body={message} action={onRetry && <Button variant="secondary" onClick={onRetry}>Try again</Button>} />
    </Card>
  );
}
/** Shows a skeleton while loading, the error with a retry, or the page. */
export function Loaded<T>({ state, children }: { state: { data: T | null; error: string | null; loading: boolean; reload: () => void }; children: (d: T) => ReactNode }) {
  if (state.data === null && state.loading) return <PageSkeleton />;
  if (state.data === null) return <ErrorState message={state.error ?? "Something went wrong."} onRetry={state.reload} />;
  return <>{children(state.data)}</>;
}

export function InfoNote({ children, tone = "blue", icon: Icon = Info, className }: { children: ReactNode; tone?: "blue" | "amber" | "teal" | "slate" | "red" | "green"; icon?: LucideIcon; className?: string }) {
  const c = { blue: "bg-blue-50/70 border-blue-100 text-blue-900", amber: "bg-amber-50/80 border-amber-200 text-amber-900", teal: "bg-teal-50/70 border-teal-100 text-teal-900", slate: "bg-slate-50 border-slate-200 text-slate-700", red: "bg-red-50 border-red-200 text-red-900", green: "bg-emerald-50 border-emerald-200 text-emerald-900" }[tone];
  return (
    <div role={tone === "red" ? "alert" : undefined} className={cn("flex gap-2.5 rounded-lg border px-3.5 py-2.5 text-xs leading-relaxed", c, className)}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0 opacity-80" /><div className="min-w-0">{children}</div>
    </div>
  );
}

/* ---------------- Tables ---------------- */
export function TableWrap({ children, className, min = 720 }: { children: ReactNode; className?: string; min?: number }) {
  return <div className={cn("scrollbar-thin overflow-x-auto", className)}><table className="w-full text-left text-sm" style={{ minWidth: min }}>{children}</table></div>;
}
export const th = "px-4 py-2.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500 bg-slate-50/80 border-b border-slate-100 whitespace-nowrap";
export const td = "px-4 py-3 border-b border-slate-100 text-slate-700";

export function SortTh<K extends string>({ label, k, sort, onSort, className }: { label: string; k: K; sort: { key: K; dir: "asc" | "desc" }; onSort: (k: K) => void; className?: string }) {
  const active = sort.key === k;
  return (
    <th className={cn(th, className)} aria-sort={active ? (sort.dir === "asc" ? "ascending" : "descending") : "none"}>
      <button onClick={() => onSort(k)} className={cn("inline-flex items-center gap-1 uppercase hover:text-slate-800", active && "text-slate-800")}>
        {label}{active ? sort.dir === "asc" ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" /> : <ArrowUpDown className="h-3 w-3 opacity-50" />}
      </button>
    </th>
  );
}

/** Paging for lists the server pages: page is 1-based. */
export function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  const first = Math.max(1, Math.min(page - 3, pages - 6));
  const nums = Array.from({ length: Math.min(7, pages) }, (_, i) => first + i);
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs text-slate-500">
      <span>Showing <b className="text-slate-700">{from}</b>–<b className="text-slate-700">{to}</b> of <b className="text-slate-700">{total.toLocaleString("en-US")}</b></span>
      <div className="flex items-center gap-1">
        <button disabled={page <= 1} onClick={() => onPage(page - 1)} className="flex h-7 w-7 items-center justify-center rounded-md border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40" aria-label="Previous page"><ChevronLeft className="h-4 w-4" /></button>
        {nums.map((n) => (
          <button key={n} onClick={() => onPage(n)} aria-current={page === n ? "page" : undefined} className={cn("h-7 min-w-7 rounded-md px-2 text-xs font-medium", page === n ? "bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50")}>{n}</button>
        ))}
        <button disabled={page >= pages} onClick={() => onPage(page + 1)} className="flex h-7 w-7 items-center justify-center rounded-md border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40" aria-label="Next page"><ChevronRight className="h-4 w-4" /></button>
      </div>
    </div>
  );
}

/* ---------------- Tabs, segmented, progress, avatar ---------------- */
export function Tabs<T extends string>({ tabs, value, onChange, className }: { tabs: { id: T; label: string; icon?: LucideIcon; count?: number }[]; value: T; onChange: (t: T) => void; className?: string }) {
  return (
    <div role="tablist" className={cn("scrollbar-thin flex gap-1 overflow-x-auto border-b border-slate-200", className)}>
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={cn("-mb-px inline-flex items-center gap-2 whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-medium transition", value === t.id ? "border-teal-600 text-teal-700" : "border-transparent text-slate-500 hover:text-slate-800")}>
          {t.icon && <t.icon className="h-4 w-4" />}{t.label}
          {t.count !== undefined && <span className="rounded-full bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}
export function Segmented<T extends string>({ options, value, onChange }: { options: { id: T; label: string }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div className="inline-flex rounded-lg bg-slate-100 p-0.5">
      {options.map((o) => (
        <button key={o.id} onClick={() => onChange(o.id)} aria-pressed={value === o.id}
          className={cn("rounded-md px-2.5 py-1 text-xs font-medium transition", value === o.id ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800")}>{o.label}</button>
      ))}
    </div>
  );
}
export function Progress({ value, tone = "teal", className }: { value: number; tone?: "teal" | "red" | "amber" | "green" | "blue"; className?: string }) {
  const c = { teal: "bg-teal-500", red: "bg-red-500", amber: "bg-amber-500", green: "bg-emerald-500", blue: "bg-blue-500" }[tone];
  return (
    <div className={cn("h-2 w-full overflow-hidden rounded-full bg-slate-100", className)} role="progressbar" aria-valuenow={Math.round(value)} aria-valuemin={0} aria-valuemax={100}>
      <div className={cn("h-full rounded-full transition-all duration-300", c)} style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </div>
  );
}
export function initials(name: string): string {
  const parts = name.replace(/@.*$/, "").split(/[\s._-]+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "?") + (parts[1]?.[0] ?? "")).toUpperCase();
}
export function Avatar({ name, className }: { name: string; className?: string }) {
  return <div className={cn("flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-teal-500 to-indigo-600 text-xs font-semibold text-white", className)}>{initials(name)}</div>;
}

/** A secret that is shown once, with a copy button. */
export function Secret({ value, label }: { value: string; label: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50/60 p-2.5">
      <code aria-label={label} className="min-w-0 flex-1 break-all font-mono text-xs text-slate-800">{value}</code>
      <Button size="sm" variant="secondary" icon={copied ? Check : Copy} onClick={() => { void navigator.clipboard?.writeText(value).then(() => setCopied(true)); }}>{copied ? "Copied" : "Copy"}</Button>
    </div>
  );
}
