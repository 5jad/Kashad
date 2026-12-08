import type { Metadata } from "next";
import { OrgList } from "./org-list";

export const metadata: Metadata = { title: "منظماتي" };

export default function OrgPage() {
  return <OrgList />;
}
