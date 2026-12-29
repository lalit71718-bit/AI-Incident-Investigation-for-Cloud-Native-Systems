import { cookies } from "next/headers";
import { redirect } from "next/navigation";

export type SessionUser = { id: string; email: string; name: string };
/** created and site help to tell companies with the same name apart; an older server does not send them. */
export type OrgRef = { id: string; name: string; role: string; created?: string; site?: string | null };
/** The company that is open, and what this person may do in it. The server checks every request again. */
export type Org = OrgRef & { roleLabel: string; permissions: string[] };

/**
 * no-backend: BACKEND_URL is not set, so there is no login (built-in handlers, local development).
 * open:       the backend does not require login.
 * user / anon: login is required; the visitor is signed in or not.
 * error:      the backend could not be reached.
 */
export type Session =
  | { mode: "no-backend" }
  | { mode: "open" }
  | { mode: "anon" }
  | { mode: "user"; user: SessionUser; org: Org | null; orgs: OrgRef[] }
  | { mode: "error"; message: string };

export const backendUrl = () => process.env.BACKEND_URL?.replace(/\/$/, "") || null;

async function backendFetch(path: string): Promise<Response> {
  const backend = backendUrl();
  if (!backend) throw new Error("BACKEND_URL is not set");
  const cookie = (await cookies()).toString();
  // The free API instance can need a minute to wake up, so allow a long wait.
  return fetch(`${backend}${path}`, { headers: { cookie }, cache: "no-store", signal: AbortSignal.timeout(90_000) });
}

export async function getSession(): Promise<Session> {
  if (!backendUrl()) return { mode: "no-backend" };
  try {
    const res = await backendFetch("/api/auth/me");
    if (!res.ok) return { mode: "error", message: `The backend answered ${res.status}.` };
    const d = (await res.json()) as { authRequired: boolean; user: SessionUser | null; org?: Org | null; orgs?: OrgRef[] };
    if (d.user) return { mode: "user", user: d.user, org: d.org ?? null, orgs: d.orgs ?? [] };
    return d.authRequired ? { mode: "anon" } : { mode: "open" };
  } catch (e) {
    return { mode: "error", message: e instanceof Error ? e.message : "The backend could not be reached." };
  }
}

/** Sends visitors without a session to the sign-in page, and people without a company to the page that creates one. */
export function requireCompany(s: Session, next?: string): void {
  if (s.mode === "anon") redirect(next ? `/login?next=${encodeURIComponent(next)}` : "/login");
  if (s.mode === "user" && !s.org) redirect("/welcome");
}

/** True when the browser sent no session cookie, so the visitor cannot be signed in and the backend need not be asked. */
export async function hasNoSessionCookie(): Promise<boolean> {
  return !(await cookies()).has("aegis_session");
}

export async function backendJson<T>(path: string): Promise<T | null> {
  try {
    const res = await backendFetch(path);
    return res.ok ? ((await res.json()) as T) : null;
  } catch {
    return null;
  }
}
