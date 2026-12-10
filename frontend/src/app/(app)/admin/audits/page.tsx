import type { Metadata } from "next";
import { AuditQueue } from "./audit-queue";

export const metadata: Metadata = { title: "تدقيق المراجعات" };

export default function AuditsPage() {
  return <AuditQueue />;
}
