import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Bell, Building2, ChevronDown, HelpCircle, KeyRound, LogOut, Menu, Search, ShieldAlert, Unplug, Upload } from "lucide-react";
import { useSession } from "@/auth.tsx";
import { api } from "@/lib/api.ts";
import type { Overview, Page, UserSummary } from "@/lib/types.ts";
import { Avatar, RiskScore, useDebounced } from "@/components/ui.tsx";
import { cn } from "@/lib/cn.ts";
import { ago } from "@/lib/format.ts";

const CRUMBS: Record<string, string> = {
  alerts: "Alerts", users: "Users", "data-sources": "Data Sources", upload: "Upload", reports: "Reports", activity: "Audit Logs", settings: "Settings",
  help: "Help & Guide", organisations: "Organisations", new: "New organisation", federation: "Federated Learning", account: "Account",
};

function Crumbs({ isOwner }: { isOwner: boolean }) {
  const { pathname } = useLocation();
  const parts = pathname.split("/").filter(Boolean);
  const trail: { label: string; to: string }[] = [];
  parts.forEach((p, i) => trail.push({ label: CRUMBS[p] ?? decodeURIComponent(p), to: "/" + parts.slice(0, i + 1).join("/") }));
  return (
    <nav aria-label="Breadcrumb" className="hidden min-w-0 items-center gap-2 overflow-hidden text-sm sm:flex">
      <Link to="/" className="shrink-0 whitespace-nowrap text-slate-400 hover:text-slate-600">{isOwner ? "Platform" : "Drift Mining"}</Link>
      {trail.map((t, i) => (
        <span key={t.to} className="flex min-w-0 items-center gap-2">
          <span className="text-slate-300">/</span>
          {i === trail.length - 1 ? <span className="truncate font-medium text-slate-900" aria-current="page">{t.label}</span> : <Link to={t.to} className="whitespace-nowrap text-slate-400 hover:text-slate-600">{t.label}</Link>}
        </span>
      ))}
    </nav>
  );
}

/** Closes a popover when you click elsewhere or press Escape. */
function usePopover() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", down); document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", down); document.removeEventListener("keydown", key); };
  }, [open]);
  return { open, setOpen, ref };
}

function UserSearch({ threshold }: { threshold: number }) {
  const [q, setQ] = useState("");
  const dq = useDebounced(q.trim(), 250);
  const [hits, setHits] = useState<UserSummary[]>([]);
  const pop = usePopover();
  const nav = useNavigate();
  useEffect(() => {
    if (dq.length < 2) { setHits([]); return; }
    let live = true;
    api.get<Page<UserSummary>>("/users", { search: dq, limit: 6 }).then((p) => { if (live) setHits(p.items); }).catch(() => { if (live) setHits([]); });
    return () => { live = false; };
  }, [dq]);
  const go = (to: string) => { pop.setOpen(false); setQ(""); nav(to); };
  return (
    <div ref={pop.ref} className="relative hidden w-72 md:block lg:w-72 2xl:w-96">
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
      <input value={q} onChange={(e) => { setQ(e.target.value); pop.setOpen(true); }} onFocus={() => pop.setOpen(true)} aria-label="Search users"
        onKeyDown={(e) => { if (e.key === "Enter" && q.trim()) go(hits[0] ? `/users/${encodeURIComponent(hits[0].user_id)}` : `/users?search=${encodeURIComponent(q.trim())}`); }}
        placeholder="Search users by ID or e-mail…" className="h-9 w-full rounded-lg border border-slate-200 bg-slate-50 pl-9 pr-3 text-sm placeholder:text-slate-400 focus:border-teal-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-teal-500/20" />
      {pop.open && dq.length >= 2 && (
        <div className="absolute left-0 right-0 top-11 z-40 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl">
          {hits.length === 0 ? <p className="px-4 py-3 text-sm text-slate-500">No user matches “{dq}”.</p> : (
            <ul>{hits.map((u) => (
              <li key={u.user_id}>
                <button onClick={() => go(`/users/${encodeURIComponent(u.user_id)}`)} className="flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left hover:bg-slate-50">
                  <span className="min-w-0"><span className="block truncate text-sm font-medium text-slate-900">{u.user_id}</span><span className="block truncate text-xs text-slate-500">{u.email ?? u.department ?? "no more details"}</span></span>
                  <RiskScore risk={u.latest_risk} threshold={threshold} />
                </button>
              </li>))}
            </ul>)}
          <button onClick={() => go(`/users?search=${encodeURIComponent(dq)}`)} className="w-full border-t border-slate-100 px-4 py-2 text-left text-xs font-medium text-teal-700 hover:bg-slate-50">See all matches</button>
        </div>
      )}
    </div>
  );
}

interface Note { icon: typeof Bell; tone: string; title: string; body: string; to: string }
function notesFrom(o: Overview): Note[] {
  const n: Note[] = [];
  if (o.open_alerts > 0) n.push({ icon: ShieldAlert, tone: "text-red-600 bg-red-50", title: `${o.open_alerts} alert${o.open_alerts === 1 ? "" : "s"} need a decision`, body: "Open the list and mark each Safe, Suspicious or Lock.", to: "/alerts?status=open" });
  if (!o.lock_callback_configured) n.push({ icon: Unplug, tone: "text-amber-700 bg-amber-50", title: "Lock is not connected yet", body: "Add the address of your own system so Lock can reach it.", to: "/settings?tab=lock" });
  if (!o.last_ingest_at) n.push({ icon: Upload, tone: "text-blue-700 bg-blue-50", title: "No activity uploaded yet", body: "Upload an export of your activity log to get started.", to: "/data-sources/upload" });
  else if (o.last_score_run?.status === "failed") n.push({ icon: ShieldAlert, tone: "text-red-600 bg-red-50", title: "The last scoring run failed", body: o.last_score_run.error ?? "Open Overview and press Score now.", to: "/" });
  return n;
}

export function Topbar({ onMenu, overview }: { onMenu: () => void; overview: Overview | null }) {
  const { me, signOut } = useSession();
  const bell = usePopover();
  const prof = usePopover();
  const nav = useNavigate();
  if (!me) return null;
  const isOwner = me.role === "platform_owner";
  const notes = overview ? notesFrom(overview) : [];
  return (
    <header className="topbar sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-slate-200 bg-white/90 px-4 backdrop-blur sm:px-6">
      <button onClick={onMenu} className="rounded-md p-2 text-slate-500 hover:bg-slate-100 lg:hidden" aria-label="Open menu"><Menu className="h-5 w-5" /></button>
      <div className="min-w-0 flex-1"><Crumbs isOwner={isOwner} /></div>

      {overview && (
        <Link to="/settings" className="hidden items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 xl:flex xl:max-w-56" title={`${overview.name}: organisation settings`}>
          <Building2 className="h-4 w-4 shrink-0 text-slate-400" /><span className="truncate">{overview.name}</span>
        </Link>
      )}
      {overview && <UserSearch threshold={overview.alert_threshold} />}

      {overview && (
        <div ref={bell.ref} className="relative">
          <button onClick={() => bell.setOpen(!bell.open)} className="relative rounded-lg p-2 text-slate-500 hover:bg-slate-100" aria-label={`Needs attention: ${notes.length}`} aria-expanded={bell.open}>
            <Bell className="h-5 w-5" />
            {notes.length > 0 && <span className="absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-red-500 px-1 text-[10px] font-semibold text-white">{notes.length}</span>}
          </button>
          {bell.open && (
            <div className="absolute right-0 top-11 z-40 w-80 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl">
              <p className="border-b border-slate-100 px-4 py-3 text-sm font-semibold text-slate-900">Needs attention</p>
              {notes.length === 0 ? <p className="px-4 py-6 text-center text-sm text-slate-500">Nothing needs you right now.</p> : (
                <ul>{notes.map((n) => (
                  <li key={n.title}><button onClick={() => { bell.setOpen(false); nav(n.to); }} className="flex w-full gap-3 px-4 py-3 text-left hover:bg-slate-50">
                    <span className={cn("flex h-8 w-8 shrink-0 items-center justify-center rounded-lg", n.tone)}><n.icon className="h-4 w-4" /></span>
                    <span><span className="block text-sm font-medium text-slate-900">{n.title}</span><span className="block text-xs text-slate-500">{n.body}</span></span>
                  </button></li>))}
                </ul>)}
              {overview.last_ingest_at && <p className="border-t border-slate-100 px-4 py-2 text-[11px] text-slate-400">Last upload {ago(overview.last_ingest_at)}</p>}
            </div>
          )}
        </div>
      )}
      <Link to="/help" className="rounded-lg p-2 text-slate-500 hover:bg-slate-100" aria-label="Help"><HelpCircle className="h-5 w-5" /></Link>

      <div ref={prof.ref} className="relative">
        <button onClick={() => prof.setOpen(!prof.open)} className="flex items-center gap-2 rounded-lg p-1 pr-2 hover:bg-slate-100" aria-expanded={prof.open} aria-label="Account menu">
          <Avatar name={me.email} />
          <span className="hidden text-left leading-tight sm:block"><span className="block max-w-40 truncate text-sm font-medium text-slate-900">{me.email}</span><span className="block text-[11px] text-slate-500">{isOwner ? "Platform Owner" : "Organisation Admin"}</span></span>
          <ChevronDown className="hidden h-4 w-4 text-slate-400 sm:block" />
        </button>
        {prof.open && (
          <div className="absolute right-0 top-12 z-40 w-56 overflow-hidden rounded-xl border border-slate-200 bg-white py-1 shadow-xl">
            <button onClick={() => { prof.setOpen(false); nav(isOwner ? "/account" : "/settings?tab=security"); }} className="flex w-full items-center gap-2 px-4 py-2 text-sm text-slate-700 hover:bg-slate-50"><KeyRound className="h-4 w-4 text-slate-400" />Change password</button>
            <button onClick={signOut} className="flex w-full items-center gap-2 px-4 py-2 text-sm text-slate-700 hover:bg-slate-50"><LogOut className="h-4 w-4 text-slate-400" />Sign out</button>
          </div>
        )}
      </div>
    </header>
  );
}
