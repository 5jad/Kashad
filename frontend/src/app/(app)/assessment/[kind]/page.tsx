import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { AssessmentView } from "./assessment-view";

export const metadata: Metadata = { title: "التقييم" };

export default async function AssessmentPage({ params }: PageProps<"/assessment/[kind]">) {
  const { kind } = await params;
  if (kind !== "entry" && kind !== "git") notFound();
  return <AssessmentView kind={kind} />;
}
