import { redirect } from "next/navigation";
import { AppFrame } from "@/components/app/AppFrame";
import { PageHead } from "@/components/app/Shell";
import { Setup } from "@/components/Setup";
import { backendUrl, getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Set up your company | AEGIS" };
export const dynamic = "force-dynamic";

export default async function StartPage() {
  const s = await getSession();
  requireCompany(s);
  if (s.mode !== "user" || !s.org) redirect("/dashboard");
  return (
    <AppFrame active="start" user={s.user} org={s.org} orgs={s.orgs}>
      <div className="mx-auto max-w-[1440px] px-4 pb-12 md:px-7"><div className="max-w-[48rem]">
        <PageHead title={`Set up ${s.org.name}`} text="Four easy steps. For step 2 you need an engineer. You can stop at any time and go on later." />
        <Setup key={s.org.id} orgId={s.org.id} endpoint={`${backendUrl()}/api/otlp`} />
      </div></div>
    </AppFrame>
  );
}
