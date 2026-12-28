/** Where to go after signing in. Only two known pages, so that a crafted link cannot send people to another site. */
export function safeNext(next: unknown): string {
  return typeof next === "string" && (next === "/invite" || /^\/workbench\?incident=[A-Za-z0-9_-]{1,80}$/.test(next)) ? next : "/dashboard";
}
