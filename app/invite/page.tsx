import { CardPage } from "@/components/CardPage";
import { InviteAnswer } from "@/components/InviteAnswer";

export const metadata = { title: "Invitation | AEGIS", robots: { index: false } };

export default function InvitePage() {
  return <CardPage badge="INVITATION" title="Join a company"><InviteAnswer /></CardPage>;
}
