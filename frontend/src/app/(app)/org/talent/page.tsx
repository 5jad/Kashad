import type { Metadata } from "next";
import { TalentView } from "./talent-view";

export const metadata: Metadata = { title: "المواهب والتوظيف" };

export default function TalentPage() {
  return <TalentView />;
}
