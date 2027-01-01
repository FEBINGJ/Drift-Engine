import { cn } from "@/lib/cn.ts";

export function Logo({ compact, dark = true }: { compact?: boolean; dark?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <div className="relative flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-teal-400 to-teal-600 shadow-sm">
        <svg viewBox="0 0 24 24" className="h-5 w-5 text-white" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M3 17c3 0 3-6 6-6s3 4 6 4 3-8 6-8" />
          <circle cx="21" cy="7" r="1.6" fill="currentColor" stroke="none" />
        </svg>
      </div>
      {!compact && (
        <div className="text-left leading-tight">
          <p className={cn("text-sm font-bold tracking-[0.14em]", dark ? "text-white" : "text-slate-900")}>DRIFT MINING</p>
          <p className={cn("text-[10px] font-medium tracking-wide", dark ? "text-slate-400" : "text-slate-500")}>Behaviour Drift Detection</p>
        </div>
      )}
    </div>
  );
}
