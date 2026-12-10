import type { Metadata } from "next";
import { ReviewProjects } from "./review-projects";

export const metadata: Metadata = { title: "مشاريع أشرف عليها" };

export default function ReviewProjectsPage() {
  return <ReviewProjects />;
}
