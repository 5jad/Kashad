import type { Metadata } from "next";
import { TaskView } from "./task-view";

export const metadata: Metadata = { title: "تاسك" };

export default async function TaskPage({ params }: PageProps<"/tasks/[id]">) {
  const { id } = await params;
  return <TaskView id={id} />;
}
