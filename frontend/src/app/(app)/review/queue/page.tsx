import type { Metadata } from "next";
import { ReviewQueueView } from "./review-queue-view";

export const metadata: Metadata = { title: "طابور المراجعة" };

export default function ReviewQueuePage() {
  return <ReviewQueueView />;
}
