import { PlatformDashboard, type Platform } from "@/components/PlatformDashboard";
import { backendJson, backendUrl, getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Dashboard | AEGIS" };
export const dynamic = "force-dynamic";

export default async function DashboardPage() {
  // Asked at the same time: waiting for one before the other doubled the delay.
  const [s, platform] = await Promise.all([getSession(), backendUrl() ? backendJson<Platform>("/api/platform") : null]);
  requireCompany(s);

  if (s.mode === "no-backend") {
    return <PlatformDashboard user={null} platform={null} notice="Local mode: no backend is connected, so there is no login and no platform confidence data. Set BACKEND_URL to see them. The workbench still works with its built-in offline analyzer." />;
  }
  if (s.mode === "error") {
    return <PlatformDashboard user={null} platform={null} notice={`The server did not answer (${s.message}). The free API may be waking up: reload in a minute.`} />;
  }
  const signedIn = s.mode === "user" ? { user: s.user, org: s.org, orgs: s.orgs } : { user: null };
  return <PlatformDashboard {...signedIn} platform={platform} />;
}
