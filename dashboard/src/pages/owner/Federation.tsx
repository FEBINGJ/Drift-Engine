import { ArrowRight, Building2, Cloud, EyeOff, Lock, Network, Server } from "lucide-react";
import { Card, CardHeader, InfoNote, PageHeader } from "@/components/ui.tsx";

function Box({ icon: Icon, title, lines, tone }: { icon: typeof Cloud; title: string; lines: string[]; tone: "teal" | "slate" }) {
  return (
    <div className={tone === "teal" ? "rounded-xl border border-teal-200 bg-teal-50/60 p-4" : "rounded-xl border border-slate-200 bg-white p-4"}>
      <div className="flex items-center gap-2 text-sm font-semibold text-slate-900"><Icon className="h-4 w-4 text-teal-600" />{title}</div>
      <ul className="mt-2 space-y-1 text-xs text-slate-600">{lines.map((l) => <li key={l}>{l}</li>)}</ul>
    </div>
  );
}

export function Federation() {
  return (
    <>
      <PageHeader title="Federated learning" subtitle="How organisations can help each other's detection without sharing any activity." />
      <Card className="mb-6">
        <CardHeader title="How it works" icon={Network} subtitle="Federated averaging (FedAvg), run with Flower" />
        <div className="grid items-center gap-3 px-5 py-6 md:grid-cols-[1fr_auto_1fr_auto_1fr]">
          <Box icon={Building2} title="Each organisation" tone="slate" lines={["Trains the model on its own users' activity", "Raw activity never leaves", "Keeps its own personal baselines"]} />
          <ArrowRight className="mx-auto hidden h-5 w-5 rotate-0 text-slate-300 md:block" />
          <Box icon={Server} title="Aggregation" tone="teal" lines={["Receives only model weights", "Averages them into one shared model", "Sends the shared model back"]} />
          <ArrowRight className="mx-auto hidden h-5 w-5 text-slate-300 md:block" />
          <Box icon={Building2} title="Each organisation again" tone="slate" lines={["Starts from the shared model", "Fine-tunes it on its own data", "Its final model stays local"]} />
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="What is shared, and what is not" icon={EyeOff} />
          <div className="grid gap-4 px-5 py-4 text-sm sm:grid-cols-2">
            <div>
              <p className="mb-2 text-xs font-semibold text-emerald-700">Shared</p>
              <ul className="space-y-1.5 text-slate-600"><li>Model weights (numbers)</li><li>Training round counts</li></ul>
            </div>
            <div>
              <p className="mb-2 text-xs font-semibold text-red-700">Never shared</p>
              <ul className="space-y-1.5 text-slate-600"><li>Activity logs or events</li><li>User identifiers</li><li>Personal baselines</li><li>Alerts and decisions</li></ul>
            </div>
          </div>
        </Card>
        <Card>
          <CardHeader title="What you can see here" icon={Lock} />
          <div className="space-y-3 px-5 py-4 text-sm text-slate-600">
            <p>As platform owner you see organisations, counts and settings. You cannot read anyone's activity, and this page shows no live numbers because none are collected.</p>
            <p>An organisation that has activity from the CERT research data starts from the shared model. Any other organisation trains its own model from its uploads once it has enough history. Both are set up automatically.</p>
          </div>
        </Card>
      </div>

      <InfoNote tone="teal" icon={Cloud} className="mt-6">
        <b>The evaluation runs offline.</b> The comparison of local-only, federated and centralised models is run on the CERT research data and reported in the final evaluation (Phase 9). Its results will be written up there, not guessed here.
      </InfoNote>
    </>
  );
}
