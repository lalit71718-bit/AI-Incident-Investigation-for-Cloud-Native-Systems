import { Logo } from "./Logo";

export function PageLoading({ what }: { what: string }) {
  return (
    <main className="bg-ui-bg flex min-h-screen flex-col items-center justify-center gap-5 px-5 text-center text-ui-ink">
      <Logo className="h-9" />
      <p role="status" className="badge active-glow">OPENING {what.toUpperCase()}…</p>
      <p className="max-w-sm text-sm text-ui-ink2">If nobody has used the site for a while, the server needs up to a minute to wake up.</p>
    </main>
  );
}
