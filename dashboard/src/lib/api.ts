// One place that talks to the server. The token lives in sessionStorage, so closing the tab signs you out.

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const BASE = (import.meta.env?.VITE_API_URL as string | undefined) ?? "/api";
const KEY = "drift.token";
let token: string | null = null;
let onExpired: (() => void) | null = null;

try { token = sessionStorage.getItem(KEY); } catch { /* storage can be blocked; then every page load asks to sign in */ }

export function setToken(t: string | null): void {
  token = t;
  try { if (t) sessionStorage.setItem(KEY, t); else sessionStorage.removeItem(KEY); } catch { /* ignore */ }
}
export const hasToken = (): boolean => token !== null;
export function onSessionExpired(fn: () => void): void { onExpired = fn; }

/** FastAPI sends {"detail": "text"} or {"detail": [{"loc": [...], "msg": "..."}]}. Make a sentence of either. */
export function messageFrom(body: unknown, status: number): string {
  const d = (body as { detail?: unknown } | null)?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d.length) {
    return d.map((e) => {
      const loc = Array.isArray(e?.loc) ? e.loc.filter((x: unknown) => x !== "body" && x !== "query").join(" ") : "";
      return `${loc ? loc + ": " : ""}${e?.msg ?? "not valid"}`;
    }).join(". ");
  }
  if (status === 413) return "That file is larger than the server accepts.";
  if (status === 429) return "Too many attempts. Wait a little and try again.";
  if (status >= 500) return "The server had a problem. Try again, and check its terminal if it keeps happening.";
  return `The request failed (HTTP ${status}).`;
}

interface Options {
  body?: unknown;                       // sent as JSON
  form?: FormData;                      // sent as multipart
  urlencoded?: Record<string, string>;  // sent as a form (login)
  query?: Record<string, string | number | boolean | null | undefined>;
  quiet401?: boolean;                   // a 401 here is an answer, not an expired session (the login form)
}

function url(path: string, query?: Options["query"]): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  const s = q.toString();
  return `${BASE}${path}${s ? "?" + s : ""}`;
}

async function send(method: string, path: string, o: Options = {}): Promise<Response> {
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  let body: BodyInit | undefined;
  if (o.form) body = o.form;
  else if (o.urlencoded) { body = new URLSearchParams(o.urlencoded); }
  else if (o.body !== undefined) { body = JSON.stringify(o.body); headers["Content-Type"] = "application/json"; }
  let res: Response;
  try {
    res = await fetch(url(path, o.query), { method, headers, body });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Check that it is running (python -m uvicorn backend.app.main:app --port 8000).");
  }
  if (!res.ok) {
    let parsed: unknown = null;
    try { parsed = await res.json(); } catch { /* not JSON */ }
    if (res.status === 401 && !o.quiet401 && token) { setToken(null); onExpired?.(); }
    throw new ApiError(res.status, messageFrom(parsed, res.status));
  }
  return res;
}

async function json<T>(method: string, path: string, o?: Options): Promise<T> {
  return (await send(method, path, o)).json() as Promise<T>;
}

export const api = {
  get: <T>(path: string, query?: Options["query"]) => json<T>("GET", path, { query }),
  post: <T>(path: string, body?: unknown, query?: Options["query"]) => json<T>("POST", path, { body, query }),
  patch: <T>(path: string, body: unknown) => json<T>("PATCH", path, { body }),
  put: <T>(path: string, body: unknown) => json<T>("PUT", path, { body }),
  del: <T>(path: string) => json<T>("DELETE", path),
  upload: <T>(path: string, form: FormData) => json<T>("POST", path, { form }),
  login: <T>(email: string, password: string) => json<T>("POST", "/auth/login", { urlencoded: { username: email, password }, quiet401: true }),
  /** A file the server sends back (the refused-rows list, the sample files): downloaded through the browser. */
  async download(path: string, filename: string): Promise<void> {
    const res = await send("GET", path);
    const href = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = href; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
  },
};
