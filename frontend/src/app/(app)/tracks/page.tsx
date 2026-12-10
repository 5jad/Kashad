import type { Metadata } from "next";
import { TracksList } from "./tracks-list";

export const metadata: Metadata = { title: "المسارات" };

export default function TracksPage() {
  return <TracksList />;
}
