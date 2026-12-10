import type { Metadata } from "next";
import { DisputeList } from "./dispute-list";

export const metadata: Metadata = { title: "النزاعات" };

export default function DisputesPage() {
  return <DisputeList />;
}
