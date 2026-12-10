import type { Metadata } from "next";
import { AdminProject } from "./admin-project";

export const metadata: Metadata = { title: "مراجعة مشروع" };

export default async function AdminProjectPage({ params }: PageProps<"/admin/projects/[id]">) {
  const { id } = await params;
  return <AdminProject id={id} />;
}
