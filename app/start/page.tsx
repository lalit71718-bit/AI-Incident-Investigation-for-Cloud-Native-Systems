import { redirect } from "next/navigation";
import { AppFrame } from "@/components/app/AppFrame";
import { PageHead } from "@/components/app/Shell";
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
    <AppFrame active="company" user={s.user} org={s.org} orgs={s.orgs}>
      <div className="mx-auto max-w-[1440px] px-4 pb-12 md:px-7"><div className="max-w-[48rem]">
        <PageHead title={`Three steps for ${s.org.name}`} text="It takes about two minutes. You can skip every step and do it later." />
        <Setup key={s.org.id} orgId={s.org.id} />
      </div></div>
    </AppFrame>
  );
}
