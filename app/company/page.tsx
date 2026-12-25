import { CompanySettings } from "@/components/CompanySettings";
import { AppHeader } from "@/components/PlatformDashboard";
import { redirect } from "next/navigation";
import { getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Company | AEGIS" };
export const dynamic = "force-dynamic";

export default async function CompanyPage() {
  const s = await getSession();
  requireCompany(s);
  if (s.mode !== "user" || !s.org) redirect("/dashboard");
  return (
    <div className="surface-cream min-h-screen text-[#050505]">
      <AppHeader active="company" user={s.user} org={s.org} orgs={s.orgs} />
      <main className="mx-auto max-w-[900px] px-5 py-8 md:px-8">
        <span className="badge badge-ink">COMPANY</span>
        <h1 className="font-display mb-6 mt-3 break-words text-3xl md:text-4xl">{s.org.name}</h1>
        <CompanySettings key={s.org.id} org={s.org} />
      </main>
    </div>
  );
}
