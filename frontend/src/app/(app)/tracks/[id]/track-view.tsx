"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useMe } from "@/components/app-shell";
import { Badge, Button, ButtonLink, Card, ErrorText } from "@/components/ui";
import { ApiError, talent, type TrackDetail } from "@/lib/api";
import { t } from "@/lib/i18n";
import { CATEGORY, PROJECT_STATUS, formatDate } from "@/lib/projects";
import { ENROLLMENT_STATUS, TRACK_STATUS } from "@/lib/talent";

const ASSIGNMENT: Record<string, string> = { active: "تشتغل عليه", completed: "مكتمل ✓", withdrawn: "طلعت منه", replaced: "طلعت منه" };

export function TrackView({ id }: { id: string }) {
  const { me } = useMe();
  const [track, setTrack] = useState<TrackDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    talent.track(id).then(setTrack).catch(() => setError("المسار غير موجود."));
  }, [id]);

  async function act(fn: () => Promise<TrackDetail>) {
    setError(null);
    setBusy(true);
    try {
      setTrack(await fn());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    } finally {
      setBusy(false);
    }
  }

  if (!track) return error ? <ErrorText>{error}</ErrorText> : <p className="text-muted">{t.loading}</p>;
  const isProgrammer = me.roles.includes("programmer");
  const live = track.my_status === "enrolled" || track.my_status === "waitlisted";
  const total = track.projects.length;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-2xl font-bold">{track.title}</h1>
          <Badge tone="muted">{TRACK_STATUS[track.status]}</Badge>
          {track.my_status && <Badge>{ENROLLMENT_STATUS[track.my_status]}</Badge>}
        </div>
        <p className="whitespace-pre-line text-muted">{track.description}</p>
        <div className="flex flex-wrap gap-1">
          {track.technologies.map((n) => <Badge key={n} tone="muted">{n}</Badge>)}
        </div>
        <p className="text-sm text-muted">
          المستوى المستهدف {t.levels[track.target_level]} · المقاعد {track.taken}/{track.seats}
          {track.waitlist > 0 && ` · ${track.waitlist} بقائمة الانتظار`}
        </p>
      </div>

      {isProgrammer && (
        <Card className="flex flex-col gap-3">
          {track.my_status === "completed" ? (
            <p>كملت المسار 🎉 الشركات اللي طلبته تشوفك ضمن مرشحيها (بدون اسمك لحد ما تقبل طلبها).</p>
          ) : live ? (
            <>
              <p>
                {track.my_status === "waitlisted"
                  ? "أنت بقائمة الانتظار. أول ما يفرغ مقعد ننقلك ونبلغك."
                  : `خلصت ${track.my_done} من ${total} مشاريع. قدّم على مشاريع المسار من القائمة تحت.`}
              </p>
              {track.my_status === "enrolled" && total > 0 && (
                <div className="h-2 overflow-hidden rounded bg-surface">
                  <div className="h-full bg-brand" style={{ width: `${(track.my_done / total) * 100}%` }} />
                </div>
              )}
              <div>
                <Button variant="ghost" disabled={busy} onClick={() => act(() => talent.drop(id))}>
                  انسحب من المسار
                </Button>
              </div>
            </>
          ) : track.blocks.length ? (
            <ul className="list-inside list-disc text-sm text-muted">
              {track.block_messages.map((m) => <li key={m}>{m}</li>)}
            </ul>
          ) : (
            <div className="flex flex-wrap items-center gap-3">
              <Button disabled={busy} onClick={() => act(() => talent.enroll(id))}>
                {track.taken >= track.seats ? "سجلني بقائمة الانتظار" : "سجلني بالمسار"}
              </Button>
              <span className="text-sm text-muted">التسجيل بمسار واحد بالمرة.</span>
            </div>
          )}
          {error && <ErrorText>{error}</ErrorText>}
        </Card>
      )}

      {track.requested_by_me && (
        <Card className="flex flex-wrap items-center justify-between gap-3">
          <p>
            هالمسار انبنى على طلبكم.
            {track.first_look_until && ` أولوية المشاهدة لكم لحد ${formatDate(track.first_look_until)}.`}
          </p>
          <ButtonLink href="/org/talent">شوف المرشحين</ButtonLink>
        </Card>
      )}

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">مشاريع المسار</h2>
        {track.projects.map((p) => (
          <Card key={p.project_id} className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-surface font-semibold">{p.order}</span>
              <div>
                <Link href={`/projects/${p.project_id}`} className="font-medium hover:text-brand">{p.title}</Link>
                <p className="text-sm text-muted">{CATEGORY[p.category]} · {PROJECT_STATUS[p.status] ?? p.status}</p>
              </div>
            </div>
            {p.my_status && <Badge tone={p.my_status === "completed" ? "brand" : "muted"}>{ASSIGNMENT[p.my_status] ?? p.my_status}</Badge>}
          </Card>
        ))}
      </section>
    </div>
  );
}
