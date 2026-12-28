import { redirect } from "next/navigation";
import { CardPage } from "@/components/CardPage";
import { SlackAnswer } from "@/components/SlackAnswer";
import { getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Connecting Slack | AEGIS", referrer: "no-referrer" as const };
export const dynamic = "force-dynamic";

/** Slack sends the person here after they allowed or refused AEGIS. */
export default async function SlackConnectedPage() {
  const s = await getSession();
  requireCompany(s);
  if (s.mode !== "user") redirect("/dashboard");
  return (
    <CardPage badge="SLACK" title="Connecting your Slack" intro="AEGIS makes the channel for your alerts.">
      <SlackAnswer />
    </CardPage>
  );
}
