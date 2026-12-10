import type { Metadata } from "next";
import { WorkspaceView } from "./workspace-view";

export const metadata: Metadata = { title: "مساحة العمل" };

export default async function WorkPage({ params }: PageProps<"/work/[id]">) {
  const { id } = await params;
  return <WorkspaceView id={id} />;
}
