import { AuthFrame } from "./AuthFrame";

export function CardPage({ badge, title, intro, children }: { badge: string; title: string; intro?: string; children: React.ReactNode }) {
  return <AuthFrame badge={badge} title={title} intro={intro}>{children}</AuthFrame>;
}
