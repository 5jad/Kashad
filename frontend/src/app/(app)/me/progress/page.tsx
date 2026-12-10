import type { Metadata } from "next";
import { MyProgress } from "./my-progress";

export const metadata: Metadata = { title: "نقاطي وشهاداتي" };

export default function MyProgressPage() {
  return <MyProgress />;
}
