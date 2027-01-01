import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, hasToken, onSessionExpired, setToken } from "./lib/api.ts";
import type { Me, Token } from "./lib/types.ts";

interface Session {
  me: Me | null;                 // null = signed out
  ready: boolean;                // false while a saved token is being checked
  expired: boolean;              // true when the server ended the session, so the login page can say so
  signIn: (email: string, password: string) => Promise<Me>;
  signOut: () => void;
}
const Ctx = createContext<Session | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(!hasToken());
  const [expired, setExpired] = useState(false);

  const signOut = useCallback(() => { setToken(null); setMe(null); }, []);

  useEffect(() => {
    onSessionExpired(() => { setMe(null); setExpired(true); });
    if (!hasToken()) return;
    api.get<Me>("/auth/me").then(setMe).catch(() => setToken(null)).finally(() => setReady(true));
  }, []);

  const signIn = useCallback(async (email: string, password: string) => {
    const t = await api.login<Token>(email, password);
    setToken(t.access_token);
    const who = await api.get<Me>("/auth/me");
    setExpired(false);
    setMe(who);
    return who;
  }, []);

  const value = useMemo(() => ({ me, ready, expired, signIn, signOut }), [me, ready, expired, signIn, signOut]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession(): Session {
  const c = useContext(Ctx);
  if (!c) throw new Error("useSession needs AuthProvider");
  return c;
}
