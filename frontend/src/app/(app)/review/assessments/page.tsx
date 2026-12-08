import type { Metadata } from "next";
import { ReviewQueue } from "./review-queue";

export const metadata: Metadata = { title: "تصحيح التقييمات" };

export default function ReviewAssessmentsPage() {
  return <ReviewQueue />;
}
