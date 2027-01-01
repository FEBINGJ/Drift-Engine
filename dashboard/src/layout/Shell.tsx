import { useEffect, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { OrgProvider, useOrg } from "@/context.tsx";
import { Sidebar } from "./Sidebar.tsx";
import { Topbar } from "./Topbar.tsx";

function Frame({ children, overview, openAlerts }: { children: ReactNode; overview: ReturnType<typeof useOrg>["overview"] | null; openAlerts: number }) {
  const [menu, setMenu] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  return (
    <div className="flex min-h-screen bg-slate-50">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[90] focus:rounded-lg focus:bg-white focus:px-3 focus:py-2 focus:text-sm focus:shadow-lg">Skip to the page</a>
      <Sidebar mobileOpen={menu} onClose={() => setMenu(false)} openAlerts={openAlerts} />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar onMenu={() => setMenu(true)} overview={overview} />
        <main id="main" className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 sm:px-6 lg:px-8">{children}</main>
        <footer className="no-print border-t border-slate-200 px-6 py-4 text-center text-[11px] tracking-wide text-slate-400">DRIFT MINING · Detect behavioural drift. Understand risk. Act early.</footer>
      </div>
    </div>
  );
}

function AdminFrame({ children }: { children: ReactNode }) {
  const { overview } = useOrg();
  return <Frame overview={overview} openAlerts={overview?.open_alerts ?? 0}>{children}</Frame>;
}

export function AdminShell({ children }: { children: ReactNode }) {
  return <OrgProvider><AdminFrame>{children}</AdminFrame></OrgProvider>;
}
export function OwnerShell({ children }: { children: ReactNode }) {
  return <Frame overview={null} openAlerts={0}>{children}</Frame>;
}
