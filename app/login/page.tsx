import Link from "next/link";
import { redirect } from "next/navigation";
import { AuthForm } from "@/components/AuthForm";
import { Logo } from "@/components/Logo";
import { safeNext } from "@/lib/next";
import { backendUrl, getSession, hasNoSessionCookie, type Session } from "@/lib/session";

export const metadata = { title: "Sign in | AEGIS" };
export const dynamic = "force-dynamic";

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ next?: string | string[] }> }) {
  // Without a session cookie the form can be shown at once; the form itself wakes the API and handles a backend without login.
  const s: Session = backendUrl() && (await hasNoSessionCookie()) ? { mode: "anon" } : await getSession();
  if (s.mode === "user" || s.mode === "open" || s.mode === "no-backend") redirect(safeNext((await searchParams).next));

  return (
    <main className="surface-cream flex min-h-screen items-center justify-center px-5 py-12 text-[#050505]">
      <div className="w-full max-w-md">
        <Link href="/" aria-label="Back to the AEGIS landing page" className="mb-8 flex justify-center"><Logo className="h-9" /></Link>
        <div className="panel p-7 shadow-[0_30px_80px_-40px_rgba(5,5,5,0.35)]">
          <span className="badge badge-ink">SIGN IN</span>
          <h1 className="font-display mt-3 text-3xl">Open the AEGIS platform</h1>
          <p className="mt-2 mb-6 text-sm text-[rgba(5,5,5,0.68)]">
            Sign in to investigate incidents, confirm or correct diagnoses, and see how much the platform can be trusted today.
          </p>
          {s.mode === "error" && (
            <p role="status" className="mb-4 rounded-xl border border-[rgba(5,5,5,0.15)] bg-[rgba(224,72,196,0.14)] px-3 py-2 text-xs">
              The server did not answer ({s.message}). The free API may be waking up; you can still try to sign in.
            </p>
          )}
          <AuthForm />
        </div>
        <p className="mt-5 text-center text-xs text-[rgba(5,5,5,0.68)]"><Link href="/" className="underline">← Back to the overview</Link></p>
      </div>
    </main>
  );
}
