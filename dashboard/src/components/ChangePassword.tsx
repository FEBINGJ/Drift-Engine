import { useState, type FormEvent } from "react";
import { api, setToken } from "@/lib/api.ts";
import type { Token } from "@/lib/types.ts";
import { Button, Field, InfoNote, Input, useAction } from "@/components/ui.tsx";
import { useToast } from "@/context.tsx";

/** Change the signed-in person's password. The server ends every older login, so the new token replaces ours. */
export function ChangePassword() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const act = useAction();
  const toast = useToast();
  const mismatch = again !== "" && next !== again;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (next !== again) return;
    const t = await act.run(() => api.post<Token>("/auth/change-password", { current_password: current, new_password: next }));
    if (t) { setToken(t.access_token); setCurrent(""); setNext(""); setAgain(""); toast("success", "Password changed", "Your other devices have been signed out."); }
  }
  return (
    <form onSubmit={submit} className="max-w-md space-y-4">
      {act.error && <InfoNote tone="red">{act.error}</InfoNote>}
      <Field label="Current password"><Input type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} /></Field>
      <Field label="New password" hint="At least 10 characters, not one character repeated, and not your e-mail address.">
        <Input type="password" autoComplete="new-password" required value={next} onChange={(e) => setNext(e.target.value)} />
      </Field>
      <Field label="New password again" error={mismatch ? "The two passwords are different." : undefined}>
        <Input type="password" autoComplete="new-password" required value={again} invalid={mismatch} onChange={(e) => setAgain(e.target.value)} />
      </Field>
      <Button busy={act.busy} disabled={mismatch}>Change password</Button>
    </form>
  );
}
