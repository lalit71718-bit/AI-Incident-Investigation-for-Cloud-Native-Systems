import { Logo } from "./Logo";

export function PageLoading({ what }: { what: string }) {
  return (
    <main className="surface-cream flex min-h-screen flex-col items-center justify-center gap-5 px-5 text-center text-[#111827]">
      <Logo className="h-9" />
      <p role="status" className="text-sm font-semibold">Opening {what}…</p>
      <p className="max-w-sm text-sm text-[rgba(17,24,39,0.68)]">If nobody has used the site for a while, the server needs up to a minute to wake up.</p>
    </main>
  );
}
