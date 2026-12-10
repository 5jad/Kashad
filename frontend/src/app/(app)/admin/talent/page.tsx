import type { Metadata } from "next";
import { AdminTalent } from "./admin-talent";

export const metadata: Metadata = { title: "المسارات والتوظيف" };

export default function AdminTalentPage() {
  return <AdminTalent />;
}
