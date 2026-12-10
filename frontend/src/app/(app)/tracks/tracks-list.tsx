"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Card } from "@/components/ui";
import { talent, type Track } from "@/lib/api";
import { t } from "@/lib/i18n";
import { ENROLLMENT_STATUS, TRACK_STATUS } from "@/lib/talent";

export function TracksList() {
  const [tracks, setTracks] = useState<Track[] | null>(null);
  useEffect(() => {
    talent.tracks().then(setTracks);
  }, []);
  if (!tracks) return <p className="text-muted">{t.loading}</p>;
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold">المسارات</h1>
        <p className="mt-1 text-sm text-muted">
          كل مسار سلسلة مشاريع تجهّزك لشي طلبته شركات حقيقية. تكمل مشاريعه، وتصير ضمن مرشحيها قبل غيرك.
        </p>
      </div>
      {tracks.length === 0 && <Card><p className="text-muted">ماكو مسارات مفتوحة هسه.</p></Card>}
      <div className="grid gap-4 md:grid-cols-2">
        {tracks.map((tr) => (
          <Link key={tr.id} href={`/tracks/${tr.id}`}>
            <Card className="flex h-full flex-col gap-3 transition hover:border-brand">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-semibold">{tr.title}</h2>
                <Badge tone={tr.status === "enrolling" ? "brand" : "muted"}>{TRACK_STATUS[tr.status]}</Badge>
                {tr.my_status && <Badge>{ENROLLMENT_STATUS[tr.my_status]}</Badge>}
              </div>
              <p className="line-clamp-2 text-sm text-muted">{tr.description}</p>
              <div className="flex flex-wrap gap-1">
                {tr.technologies.map((n) => <Badge key={n} tone="muted">{n}</Badge>)}
              </div>
              <p className="mt-auto text-sm text-muted">
                {tr.projects_count} مشاريع · المستوى {t.levels[tr.target_level]} · المقاعد {tr.taken}/{tr.seats}
                {tr.waitlist > 0 && ` · ${tr.waitlist} بالانتظار`}
              </p>
            </Card>
          </Link>
        ))}
      </div>
    </div>
  );
}
