import type { Metadata } from "next";
import { ManageProject } from "./manage-project";

export const metadata: Metadata = { title: "إدارة المشروع" };

export default async function ManageProjectPage({ params }: PageProps<"/client/projects/[id]">) {
  const { id } = await params;
  return <ManageProject id={id} />;
}
