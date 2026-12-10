import type { Metadata } from "next";
import { MyStats } from "./my-stats";

export const metadata: Metadata = { title: "درجة جودتي" };

export default function ReviewerStatsPage() {
  return <MyStats />;
}
