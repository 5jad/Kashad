import type { Metadata } from "next";
import { OrgDetail } from "./org-detail";

export const metadata: Metadata = { title: "المنظمة" };

export default async function OrgDetailPage({ params }: PageProps<"/org/[id]">) {
  const { id } = await params;
  return <OrgDetail id={id} />;
}
