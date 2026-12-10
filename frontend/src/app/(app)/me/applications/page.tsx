import type { Metadata } from "next";
import { MyApplications } from "./my-applications";

export const metadata: Metadata = { title: "تقديماتي" };

export default function MyApplicationsPage() {
  return <MyApplications />;
}
