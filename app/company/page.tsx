import { CompanySettings } from "@/components/CompanySettings";
import { AppFrame } from "@/components/app/AppFrame";
import { PageHead } from "@/components/app/Shell";
import { redirect } from "next/navigation";
import { getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Company | AEGIS" };
export const dynamic = "force-dynamic";

export default async function CompanyPage() {
  const s = await getSession();
  requireCompany(s);
  if (s.mode !== "user" || !s.org) redirect("/dashboard");
  return (
    <AppFrame active="company" user={s.user} org={s.org} orgs={s.orgs}>
      <div className="mx-auto max-w-[1440px] px-4 pb-12 md:px-7"><div className="max-w-[56rem]">
        <PageHead title="Company" text={<>People, roles and invitations of <b className="text-ui-ink">{s.org.name}</b>.</>} />
        <CompanySettings key={s.org.id} org={s.org} />
      </div></div>
    </AppFrame>
  );
}
