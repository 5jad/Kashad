import type { Metadata } from "next";
import { AdminPayments } from "./admin-payments";

export const metadata: Metadata = { title: "المدفوعات" };

export default function AdminPaymentsPage() {
  return <AdminPayments />;
}
