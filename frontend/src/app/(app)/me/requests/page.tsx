import type { Metadata } from "next";
import { MyRequests } from "./my-requests";

export const metadata: Metadata = { title: "طلبات الشركات" };

export default function MyRequestsPage() {
  return <MyRequests />;
}
