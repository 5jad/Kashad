import type { Metadata } from "next";
import { AdminQueue } from "./admin-queue";

export const metadata: Metadata = { title: "طابور المشاريع" };

export default function AdminProjectsPage() {
  return <AdminQueue />;
}
