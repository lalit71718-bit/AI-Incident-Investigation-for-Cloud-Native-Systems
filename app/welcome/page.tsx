import Link from "next/link";
import { redirect } from "next/navigation";
import { CardPage } from "@/components/CardPage";
import { ClosedCompanies } from "@/components/ClosedCompanies";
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
    <CardPage badge={s.org ? "New company" : "Last step"} title="Create your company" intro="Your company gets a private workspace. Only people you invite can see its incidents, reports and history.">
      {s.org && (
        <div className="mb-5 rounded-2xl border border-[rgba(5,5,5,0.15)] p-4 text-sm">
          <p><b>A new company starts from the beginning.</b> Nothing is copied from {s.org.name}. It needs its own:</p>
          <ol className="mt-2 list-decimal space-y-0.5 pl-5"><li>Website</li><li>App, with a new secret key</li><li>Slack group: only its own problems go there</li><li>Team: you invite its members again</li></ol>
          <p className="mt-2 text-xs text-[rgba(5,5,5,0.68)]">Only a second app of {s.org.name}? Then you need no new company: <Link href="/start" className="font-semibold underline">connect another app</Link>.</p>
        </div>
      )}
      <CreateCompany />
      <ClosedCompanies className="mt-6 rounded-2xl border border-[rgba(5,5,5,0.15)] p-4" />
      <p className="mt-5 text-xs text-[rgba(5,5,5,0.68)]">Joining a company that already uses AEGIS? Open the invitation link they sent you instead.</p>
      <div className="mt-5 flex flex-wrap items-center gap-4 text-xs">
        {s.org ? <Link href="/dashboard" className="underline">Back to {s.org.name}</Link> : <><span>Signed in as {s.user.email}</span><LogoutButton /></>}
      </div>
    </CardPage>
  );
}
