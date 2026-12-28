import { Suspense, type ReactNode } from "react";
import { AppFrame } from "@/components/app/AppFrame";
import { PageLoading } from "@/components/PageLoading";
import { WorkbenchFrame } from "@/components/workbench/Frame";
import { ToLogin } from "@/components/workbench/ToLogin";
import { WorkbenchProvider } from "@/components/workbench/state";
import { getSession, requireCompany } from "@/lib/session";

export const dynamic = "force-dynamic";

/** One frame and one state for all pages of the workbench: the session is asked for once, and moving between the pages loads nothing again. */
async function Workbench({ children }: { children: ReactNode }) {
  const s = await getSession();
  if (s.mode === "anon") return <ToLogin />; // only the browser knows the whole address, and with it the incident to come back to
  requireCompany(s);
  const [user, org, orgs] = s.mode === "user" ? [s.user, s.org, s.orgs] : [null, null, []];
  return (
    <AppFrame active="workbench" user={user} org={org} orgs={orgs}>
      <WorkbenchProvider key={org?.id} user={user} org={org}><WorkbenchFrame>{children}</WorkbenchFrame></WorkbenchProvider>
    </AppFrame>
  );
}

export default function WorkbenchLayout({ children }: { children: ReactNode }) {
  return <Suspense fallback={<PageLoading what="the workbench" />}><Workbench>{children}</Workbench></Suspense>;
}
