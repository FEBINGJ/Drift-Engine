import { useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { BarChart3, BookOpen, Building2, ChevronsLeft, ChevronsRight, Database, FileClock, Globe2, KeyRound, LayoutDashboard, Network, Settings, ShieldAlert, Users, X, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/cn.ts";
import { useSession } from "@/auth.tsx";
import { Avatar } from "@/components/ui.tsx";
import { Logo } from "./Logo.tsx";

interface Item { label: string; to: string; icon: LucideIcon; end?: boolean; badge?: number }

export function navFor(isOwner: boolean, openAlerts: number): { section: string; items: Item[] }[] {
  if (isOwner) {
    return [{
      section: "Platform",
      items: [
        { label: "Platform Overview", to: "/", icon: Globe2, end: true },
        { label: "Organisations", to: "/organisations", icon: Building2 },
        { label: "Federated Learning", to: "/federation", icon: Network },
        { label: "Audit Logs", to: "/activity", icon: FileClock },
        { label: "Account", to: "/account", icon: KeyRound },
      ],
    }];
  }
  return [{
    section: "Workspace",
    items: [
      { label: "Overview", to: "/", icon: LayoutDashboard, end: true },
      { label: "Alerts", to: "/alerts", icon: ShieldAlert, badge: openAlerts },
      { label: "Users", to: "/users", icon: Users },
      { label: "Data Sources", to: "/data-sources", icon: Database },
      { label: "Reports", to: "/reports", icon: BarChart3 },
      { label: "Audit Logs", to: "/activity", icon: FileClock },
      { label: "Settings", to: "/settings", icon: Settings },
    ],
  }];
}

export function Sidebar({ mobileOpen, onClose, openAlerts }: { mobileOpen: boolean; onClose: () => void; openAlerts: number }) {
  const { me } = useSession();
  const [collapsedPref, setCollapsed] = useState(() => { try { return localStorage.getItem("drift.rail") === "1"; } catch { return false; } });
  const loc = useLocation();
  if (!me) return null;
  const isOwner = me.role === "platform_owner";
  const collapsed = collapsedPref && !mobileOpen;
  const sections = navFor(isOwner, openAlerts);
  const toggle = () => { const v = !collapsedPref; setCollapsed(v); try { localStorage.setItem("drift.rail", v ? "1" : "0"); } catch { /* optional */ } };
  const roleText = isOwner ? "Platform Owner" : "Organisation Admin";

  return (
    <>
      {mobileOpen && <div className="fixed inset-0 z-40 bg-slate-900/50 lg:hidden" onClick={onClose} />}
      <aside aria-label="Main menu" className={cn(
        "fixed inset-y-0 left-0 z-50 flex flex-col bg-navy-900 text-slate-300 transition-all duration-200 lg:sticky lg:top-0 lg:h-screen lg:translate-x-0",
        mobileOpen ? "translate-x-0" : "-translate-x-full", collapsed ? "w-[72px]" : "w-64")}>
        <div className={cn("flex h-16 items-center border-b border-white/5", collapsed ? "justify-center px-2" : "justify-between px-5")}>
          <NavLink to="/" onClick={onClose} aria-label="Home"><Logo compact={collapsed} /></NavLink>
          <button onClick={onClose} className="rounded-md p-1 text-slate-400 hover:text-white lg:hidden" aria-label="Close menu"><X className="h-5 w-5" /></button>
        </div>

        <nav className="scrollbar-thin flex-1 overflow-y-auto px-3 py-4">
          {sections.map((s) => (
            <div key={s.section} className="mb-5">
              {!collapsed ? <p className="mb-2 px-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">{s.section}</p> : <div className="mx-auto mb-2 h-px w-6 bg-white/10" />}
              <ul className="space-y-0.5">
                {s.items.map((it) => (
                  <li key={it.to}>
                    <NavLink to={it.to} end={it.end} onClick={onClose} title={collapsed ? it.label : undefined}
                      className={({ isActive }) => cn(
                        "group relative flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-sm font-medium transition focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-400/60",
                        collapsed && "justify-center", isActive ? "bg-white/[0.08] text-white" : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-100")}>
                      {({ isActive }) => (<>
                        {isActive && <span className="absolute bottom-1.5 left-0 top-1.5 w-0.5 rounded-full bg-teal-400" />}
                        <it.icon className={cn("h-[18px] w-[18px] shrink-0", isActive ? "text-teal-400" : "text-slate-500 group-hover:text-slate-300")} />
                        {!collapsed && <span className="flex-1 text-left">{it.label}</span>}
                        {!collapsed && !!it.badge && <span className="rounded-full bg-red-500/90 px-1.5 py-0.5 text-[10px] font-semibold text-white">{it.badge}</span>}
                        {collapsed && !!it.badge && <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-red-500" />}
                      </>)}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>

        <div className="border-t border-white/5 px-3 py-3">
          <NavLink to="/help" onClick={onClose} title={collapsed ? "Help" : undefined}
            className={({ isActive }) => cn("flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-sm font-medium", collapsed && "justify-center", isActive || loc.pathname === "/help" ? "bg-white/[0.08] text-white" : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-100")}>
            <BookOpen className="h-[18px] w-[18px] shrink-0 text-slate-500" />{!collapsed && "Help & Guide"}
          </NavLink>
          <div className={cn("mt-3 flex items-center gap-3 rounded-lg bg-white/[0.04] p-2.5", collapsed && "justify-center p-2")}>
            <Avatar name={me.email} />
            {!collapsed && (
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-white">{me.email}</p>
                <p className="truncate text-[11px] text-teal-300/90">{roleText}</p>
              </div>
            )}
          </div>
          <button onClick={toggle} className="mt-2 hidden w-full items-center justify-center gap-2 rounded-lg px-2 py-1.5 text-xs text-slate-500 hover:bg-white/[0.04] hover:text-slate-300 lg:flex">
            {collapsedPref ? <ChevronsRight className="h-4 w-4" /> : <ChevronsLeft className="h-4 w-4" />}{!collapsedPref && "Collapse sidebar"}
          </button>
        </div>
      </aside>
    </>
  );
}
