import { redirect } from "next/navigation";
import { AppHeader } from "@/components/PlatformDashboard";
import { Setup } from "@/components/Setup";
import { getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Set up your company | AEGIS" };
export const dynamic = "force-dynamic";

export default async function StartPage() {
  const s = await getSession();
  requireCompany(s);
  if (s.mode !== "user" || !s.org) redirect("/dashboard");
  if (!s.org.permissions.includes("telemetry:manage")) redirect("/dashboard");
  return (
    <div className="surface-cream min-h-screen text-[#050505]">
      <AppHeader active="company" user={s.user} org={s.org} orgs={s.orgs} />
      <main className="mx-auto max-w-[760px] px-5 py-8 md:px-8">
        <span className="badge badge-ink">SET-UP</span>
        <h1 className="font-display mb-2 mt-3 break-words text-3xl md:text-4xl">Three steps for {s.org.name}</h1>
        <p className="mb-6 text-sm text-[rgba(5,5,5,0.68)]">It takes about two minutes. You can skip every step and do it later.</p>
        <Setup key={s.org.id} orgId={s.org.id} />
      </main>
    </div>
  );
}
