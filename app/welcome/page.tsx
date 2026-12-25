import Link from "next/link";
import { redirect } from "next/navigation";
import { CardPage } from "@/components/CardPage";
import { CreateCompany } from "@/components/CreateCompany";
import { LogoutButton } from "@/components/LogoutButton";
import { getSession } from "@/lib/session";

export const metadata = { title: "Create your company | AEGIS" };
export const dynamic = "force-dynamic";

export default async function WelcomePage() {
  const s = await getSession();
  if (s.mode === "anon") redirect("/login");
  if (s.mode !== "user") redirect("/dashboard");
  return (
    <CardPage badge={s.org ? "NEW COMPANY" : "LAST STEP"} title="Create your company" intro="Your company gets a private workspace. Only people you invite can see its incidents, reports and history.">
      <CreateCompany />
      <p className="mt-5 text-xs text-[rgba(5,5,5,0.68)]">Joining a company that already uses AEGIS? Open the invitation link they sent you instead.</p>
      <div className="mt-5 flex flex-wrap items-center gap-4 text-xs">
        {s.org ? <Link href="/dashboard" className="underline">← Back to {s.org.name}</Link> : <><span>Signed in as {s.user.email}</span><LogoutButton /></>}
      </div>
    </CardPage>
  );
}
