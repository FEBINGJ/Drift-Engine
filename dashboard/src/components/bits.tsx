import type { Alert } from "@/lib/types.ts";
import { normaliseFactors } from "@/lib/factors.ts";

/** "drift 91 / model 96", or "drift 91 / no model" when the model was not used. */
export function Parts({ drift, model }: { drift: number | null; model: number | null }) {
  if (drift == null && model == null) return null;
  return (
    <span className="text-xs text-slate-500">
      <span className="text-indigo-600">drift {drift == null ? "none" : Math.round(drift)}</span>
      {" / "}
      {model == null ? <span>no model</span> : <span className="text-red-600">model {Math.round(model)}</span>}
    </span>
  );
}

/** The main reason of an alert as one short line, plus how many more there are. */
export function TopReason({ alert }: { alert: Alert }) {
  const f = normaliseFactors(alert.top_factors, alert.signal);
  if (f.length === 0) return <span className="text-slate-400">no reason recorded</span>;
  return (
    <div className="min-w-0">
      <p className="truncate text-sm font-medium text-slate-800">{f[0].label}</p>
      <p className="truncate text-xs text-slate-500">{f[0].group}{f.length > 1 ? ` · +${f.length - 1} more` : ""}</p>
    </div>
  );
}
