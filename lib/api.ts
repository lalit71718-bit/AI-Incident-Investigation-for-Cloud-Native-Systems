// Calls from the browser to the API. The page says which company it is showing; the server checks the membership and refuses
// if it no longer matches, so a tab left open on one company can never act on another.

/** A refusal of the server. `data` is its whole answer. */
export type ApiError = Error & { status?: number; code?: string; data?: Record<string, unknown> };

/** "shop.example.com" is enough for a person to type. */
export const fullAddress = (typed: string) => (/^https?:\/\//i.test(typed.trim()) ? typed.trim() : `https://${typed.trim()}`);

async function readJson(url: string, init?: RequestInit) {
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch {
    throw new Error("The server could not be reached. The free API may be waking up: wait a minute and try again.");
  }
  const d = await res.json().catch(() => null);
  if (res.status === 401) throw new Error("Your session has ended. Reload the page and sign in again.");
  if (!res.ok || d === null) throw Object.assign(new Error(d?.error || `The server answered ${res.status}.`), { status: res.status, code: d?.code as string | undefined, data: d ?? undefined });
  return d;
}

export function makeApi(orgId?: string | null) {
  const headers: Record<string, string> = orgId ? { "x-aegis-org": orgId } : {};
  const json = { ...headers, "content-type": "application/json" };
  return {
    headers,
    get: (url: string) => readJson(url, { headers }),
    send: (method: "POST" | "PATCH" | "DELETE", url: string, body: unknown = {}) => readJson(url, { method, headers: json, body: JSON.stringify(body) }),
  };
}
