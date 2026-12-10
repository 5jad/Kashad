import type { Metadata } from "next";
import { Applicants } from "./applicants";

export const metadata: Metadata = { title: "المتقدمين" };

export default async function ApplicantsPage({ params }: PageProps<"/review/projects/[id]">) {
  const { id } = await params;
  return <Applicants id={id} />;
}
