import { notFound } from "next/navigation";
import { WorkbenchView } from "@/components/workbench";
import { PAGES } from "@/components/workbench/pages";

type Props = { params: Promise<{ page: string }> };
const find = async (params: Props["params"]) => { const { page } = await params; return PAGES.find((p) => p.id === page && p.id !== "incident"); };

export async function generateMetadata({ params }: Props) {
  return { title: `${(await find(params))?.label ?? "Workbench"} | AEGIS` };
}

export default async function WorkbenchFeaturePage({ params }: Props) {
  const page = await find(params);
  if (!page) notFound();
  return <WorkbenchView page={page.id} />;
}
