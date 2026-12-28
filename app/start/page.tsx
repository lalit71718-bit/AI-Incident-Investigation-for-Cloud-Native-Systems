import { redirect } from "next/navigation";
import { AppHeader } from "@/components/PlatformDashboard";
import { Setup } from "@/components/Setup";
import { backendUrl, getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Set up your company | AEGIS" };
export const dynamic = "force-dynamic";

export default async function StartPage() {
  const s = await getSession();
  requireCompany(s);
  if (s.mode !== "user" || !s.org) redirect("/dashboard");
  return (
    <div className="surface-cream min-h-screen text-[#050505]">
      <AppHeader active="start" user={s.user} org={s.org} orgs={s.orgs} />
      <main className="mx-auto max-w-[760px] px-5 py-8 md:px-8">
        <span className="badge badge-ink">SET-UP</span>
        <h1 className="font-display mb-2 mt-3 break-words text-3xl md:text-4xl">Set up {s.org.name}</h1>
        <p className="mb-6 text-sm text-[rgba(5,5,5,0.68)]">Four steps. The website takes a minute; for the telemetry you need an engineer. You can leave this page at any time and go on later.</p>
        <Setup key={s.org.id} orgId={s.org.id} endpoint={`${backendUrl()}/api/otlp`} />
      </main>
    </div>
  );
}
