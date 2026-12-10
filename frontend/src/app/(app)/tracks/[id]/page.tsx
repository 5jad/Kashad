import type { Metadata } from "next";
import { TrackView } from "./track-view";

export const metadata: Metadata = { title: "المسار" };

export default async function TrackPage({ params }: PageProps<"/tracks/[id]">) {
  const { id } = await params;
  return <TrackView id={id} />;
}
