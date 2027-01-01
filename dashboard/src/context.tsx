import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from "lucide-react";
import { api } from "@/lib/api.ts";
import type { Overview } from "@/lib/types.ts";
import { cn } from "@/lib/cn.ts";

/* ---------- Toasts: a short message after an action ---------- */
type Tone = "success" | "error" | "info" | "warning";
interface ToastItem { id: number; tone: Tone; title: string; body?: string }
interface ToastApi { toast: (tone: Tone, title: string, body?: string) => void }
const ToastCtx = createContext<ToastApi | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const next = useRef(1);
  const dismiss = useCallback((id: number) => setItems((l) => l.filter((t) => t.id !== id)), []);
  const toast = useCallback((tone: Tone, title: string, body?: string) => {
    const id = next.current++;
    setItems((l) => [...l.slice(-3), { id, tone, title, body }]);
    setTimeout(() => dismiss(id), tone === "error" ? 8000 : 4500);
  }, [dismiss]);
  const value = useMemo(() => ({ toast }), [toast]);
  const icons = { success: CheckCircle2, error: XCircle, info: Info, warning: AlertTriangle };
  const colors = { success: "text-emerald-600", error: "text-red-600", info: "text-blue-600", warning: "text-amber-600" };
  return (
    <ToastCtx.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[80] flex w-[calc(100%-2rem)] max-w-sm flex-col gap-2" aria-live="polite">
        {items.map((t) => {
          const I = icons[t.tone];
          return (
            <div key={t.id} className="pointer-events-auto flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-3.5 shadow-lg shadow-slate-900/10 animate-slide-in">
              <I className={cn("mt-0.5 h-5 w-5 shrink-0", colors[t.tone])} />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold text-slate-900">{t.title}</p>
                {t.body && <p className="mt-0.5 text-xs text-slate-600">{t.body}</p>}
              </div>
              <button onClick={() => dismiss(t.id)} className="text-slate-400 hover:text-slate-600" aria-label="Dismiss"><X className="h-4 w-4" /></button>
            </div>
          );
        })}
      </div>
    </ToastCtx.Provider>
  );
}
export function useToast(): ToastApi["toast"] {
  const c = useContext(ToastCtx);
  if (!c) throw new Error("useToast needs ToastProvider");
  return c.toast;
}

/* ---------- The organisation being looked at (admins only): its overview, kept fresh ---------- */
interface OrgCtx { overview: Overview | null; error: string | null; refresh: () => void }
const OrgContext = createContext<OrgCtx | null>(null);

export function OrgProvider({ children }: { children: ReactNode }) {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(() => {
    api.get<Overview>("/overview").then((o) => { setOverview(o); setError(null); }).catch((e: Error) => setError(e.message));
  }, []);
  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 60_000);
    return () => clearInterval(t);
  }, [refresh]);
  const value = useMemo(() => ({ overview, error, refresh }), [overview, error, refresh]);
  return <OrgContext.Provider value={value}>{children}</OrgContext.Provider>;
}
export function useOrg(): OrgCtx {
  const c = useContext(OrgContext);
  if (!c) throw new Error("useOrg needs OrgProvider");
  return c;
}
