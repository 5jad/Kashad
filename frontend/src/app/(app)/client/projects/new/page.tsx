import type { Metadata } from "next";
import { NewProject } from "./new-project";

export const metadata: Metadata = { title: "مشروع جديد" };

export default function NewProjectPage() {
  return <NewProject />;
}
