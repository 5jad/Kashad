import type { Metadata } from "next";
import { ClientProjects } from "./client-projects";

export const metadata: Metadata = { title: "مشاريعي" };

export default function ClientProjectsPage() {
  return <ClientProjects />;
}
