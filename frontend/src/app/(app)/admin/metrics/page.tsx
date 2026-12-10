import type { Metadata } from "next";
import { MetricsView } from "./metrics-view";

export const metadata: Metadata = { title: "المقاييس" };

export default function MetricsPage() {
  return <MetricsView />;
}
