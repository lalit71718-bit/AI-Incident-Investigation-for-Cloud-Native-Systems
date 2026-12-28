import Link from "next/link";
import { redirect } from "next/navigation";
import { AuthForm } from "@/components/AuthForm";
import { AuthFrame } from "@/components/AuthFrame";
import { safeNext } from "@/lib/next";
import { backendUrl, getSession, hasNoSessionCookie, type Session } from "@/lib/session";

export const metadata = { title: "Sign in | AEGIS" };
export const dynamic = "force-dynamic";

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ next?: string | string[] }> }) {
  // Without a session cookie the form can be shown at once; the form itself wakes the API and handles a backend without login.
  const s: Session = backendUrl() && (await hasNoSessionCookie()) ? { mode: "anon" } : await getSession();
  if (s.mode === "user" || s.mode === "open" || s.mode === "no-backend") redirect(safeNext((await searchParams).next));

  return (
    <AuthFrame title="Open the AEGIS platform" intro="Sign in to investigate incidents, confirm or correct diagnoses, and see how much the platform can be trusted today."
      foot={<p className="mt-6 text-sm"><Link href="/" className="underline underline-offset-4">Back to the overview</Link></p>}>
      {s.mode === "error" && (
        <p role="status" className="mb-4 rounded-xl bg-[#efece5] px-3 py-2 text-[13px]">
          The server did not answer ({s.message}). The free API may be waking up; you can still try to sign in.
        </p>
      )}
      <AuthForm />
    </AuthFrame>
  );
}
