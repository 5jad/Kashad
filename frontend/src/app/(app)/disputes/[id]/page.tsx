import type { Metadata } from "next";
import { DisputeView } from "./dispute-view";

export const metadata: Metadata = { title: "نزاع" };

export default async function DisputePage({ params }: PageProps<"/disputes/[id]">) {
  return <DisputeView id={(await params).id} />;
}
