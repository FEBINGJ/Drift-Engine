import { useState, type FormEvent } from "react";
import { Eye, EyeOff, LockKeyhole, ShieldCheck, Upload } from "lucide-react";
import { useSession } from "@/auth.tsx";
import { Button, Field, InfoNote, Input } from "@/components/ui.tsx";
import { Logo } from "@/layout/Logo.tsx";

export function Login() {
  const { signIn, expired } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try { await signIn(email.trim(), password); } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.05fr_1fr]">
      <section className="relative hidden flex-col justify-between overflow-hidden bg-navy-900 p-12 text-slate-300 lg:flex">
        <Logo />
        <div className="relative z-10 max-w-lg">
          <h1 className="text-4xl font-semibold leading-tight tracking-tight text-white">See behaviour drift early.</h1>
          <p className="mt-4 text-base leading-relaxed text-slate-400">
            Drift Mining learns what is normal for each person in your organisation and shows you who has started to move away from it, before it becomes an incident.
          </p>
          <ul className="mt-8 space-y-4 text-sm">
            {[
              { icon: Upload, t: "Upload an activity export", b: "From any system. We read who did what and when, never the content." },
              { icon: ShieldCheck, t: "Get a short list to review", b: "Each person is compared with their own past and with their peers." },
              { icon: LockKeyhole, t: "You decide", b: "Drift Mining never locks an account. Lock only asks your own system." },
            ].map((x) => (
              <li key={x.t} className="flex gap-3">
                <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white/5 text-teal-300"><x.icon className="h-4 w-4" /></span>
                <span><span className="block font-medium text-slate-100">{x.t}</span><span className="text-slate-400">{x.b}</span></span>
              </li>
            ))}
          </ul>
        </div>
        <svg viewBox="0 0 640 220" className="pointer-events-none absolute -bottom-6 left-0 w-full opacity-70" fill="none" aria-hidden="true">
          <line x1="0" y1="150" x2="640" y2="150" stroke="#2dd4bf" strokeOpacity="0.35" strokeWidth="1.5" strokeDasharray="6 7" />
          <path d="M0 152 C70 142 110 160 170 148 S270 152 330 138 S430 100 490 70 S590 30 640 16" stroke="#2dd4bf" strokeWidth="3" strokeLinecap="round" />
          <circle cx="490" cy="70" r="7" fill="#2dd4bf" stroke="#0f172a" strokeWidth="3" />
        </svg>
        <p className="relative z-10 text-xs text-slate-500">Activity metadata only. Your data stays in your organisation.</p>
      </section>

      <section className="flex items-center justify-center bg-white px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden"><Logo dark={false} /></div>
          <h2 className="text-2xl font-semibold tracking-tight text-slate-900">Sign in</h2>
          <p className="mt-1 text-sm text-slate-500">Use the e-mail and password your platform owner gave you.</p>
          <div className="mt-6 space-y-4">
            {expired && <InfoNote tone="amber"><b>You were signed out.</b> Your session ended, so please sign in again to carry on.</InfoNote>}
            {error && <InfoNote tone="red">{error}</InfoNote>}
          </div>
          <form onSubmit={submit} className="mt-5 space-y-4">
            <Field label="E-mail"><Input id="email" type="email" autoComplete="username" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@organisation.org" className="h-10" /></Field>
            <Field label="Password">
              <div className="relative">
                <Input id="pw" type={show ? "text" : "password"} autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} className="h-10 pr-10" />
                <button type="button" onClick={() => setShow(!show)} aria-label={show ? "Hide password" : "Show password"} className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:text-slate-600">
                  {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </Field>
            <Button size="lg" busy={busy} className="w-full">Sign in</Button>
          </form>
          <p className="mt-6 text-xs text-slate-500">Forgot your password? Ask the platform owner to set a new one.</p>
        </div>
      </section>
    </div>
  );
}
