"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText } from "@/components/ui";
import { ApiError, projects, type Applicant, type ProjectDetail } from "@/lib/api";
import { t } from "@/lib/i18n";
import { APPLICATION_STATUS, BLOCK_REASON, PROJECT_STATUS } from "@/lib/projects";

const PARTS: [string, string, number][] = [
  ["skills", "المهارات", 40],
  ["reliability", "الالتزام", 25],
  ["quality", "الجودة", 20],
  ["fairness", "فرصة للجدد", 15],
];

export function Applicants({ id }: { id: string }) {
  const [p, setP] = useState<ProjectDetail | null>(null);
  const [apps, setApps] = useState<Applicant[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    () =>
      Promise.all([projects.get(id), projects.applicants(id)]).then(([d, a]) => {
        setP(d);
        setApps(a);
      }),
    [id],
  );

  useEffect(() => {
    Promise.all([projects.get(id), projects.applicants(id)])
      .then(([d, a]) => {
        setP(d);
        setApps(a);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : t.genericError));
  }, [id]);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  if (!p || !apps) return error ? <ErrorText>{error}</ErrorText> : <p className="text-muted">{t.loading}</p>;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold">{p.title}</h1>
        <Badge>{PROJECT_STATUS[p.status] ?? p.status}</Badge>
        <Link href={`/projects/${p.id}`} className="text-sm text-muted underline">صفحة المشروع</Link>
        {["in_progress", "at_risk", "final_review", "delivered", "rated", "warranty", "closed"].includes(p.status) && (
          <Link href={`/work/${p.id}`} className="text-sm text-brand underline">مساحة العمل</Link>
        )}
      </div>
      <p className="text-sm leading-7 text-muted">
        الترتيب = 40% تطابق المهارات + 25% الالتزام بالمواعيد + 20% تقييم الجودة + 15% فرصة للجدد.
        الجدد ياخذون قيم افتراضية حتى ما ينظلمون. القرار النهائي إلك.
      </p>
      <ErrorText>{error}</ErrorText>

      {p.seats.map((seat) => {
        const list = apps.filter((a) => a.seat_id === seat.id);
        return (
          <Card key={seat.id}>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-semibold">{seat.role_title}</h2>
              <Badge tone="muted">{t.levels[seat.required_level]}</Badge>
              <Badge tone={seat.status === "filled" ? "brand" : "muted"}>{seat.status === "filled" ? "مشغول" : "مفتوح"}</Badge>
            </div>
            {list.length === 0 ? (
              <p className="mt-4 text-sm text-muted">ماكو متقدمين بعد.</p>
            ) : (
              <ol className="mt-4 flex flex-col gap-3">
                {list.map((a, i) => (
                  <li key={a.id} className="rounded-lg border border-line p-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-muted">#{i + 1}</span>
                        <Link href={`/p/${a.programmer_slug}`} target="_blank" className="font-semibold hover:text-brand">{a.programmer_name}</Link>
                        <Badge tone="muted">{t.levels[a.programmer_level]}</Badge>
                        <span className="text-xs text-muted">{a.completed_projects} مشاريع مكتملة</span>
                        <Badge tone={a.status === "accepted" ? "brand" : a.status === "rejected" ? "danger" : "muted"}>
                          {APPLICATION_STATUS[a.status]}
                        </Badge>
                      </div>
                      {a.ranking_score != null && (
                        <span dir="ltr" className="font-display text-lg text-brand">{Math.round(a.ranking_score * 100)}</span>
                      )}
                    </div>
                    <div className="mt-3 grid grid-cols-2 gap-2 md:grid-cols-4">
                      {PARTS.map(([key, label, w]) => (
                        <div key={key} className="text-xs">
                          <div className="flex justify-between text-muted"><span>{label} ({w}%)</span><span dir="ltr">{Math.round((a.ranking_breakdown[key] ?? 0) * 100)}</span></div>
                          <div className="mt-1 h-1.5 rounded bg-surface"><div className="h-1.5 rounded bg-brand" style={{ width: `${(a.ranking_breakdown[key] ?? 0) * 100}%` }} /></div>
                        </div>
                      ))}
                    </div>
                    {a.motivation && <p className="mt-3 whitespace-pre-wrap text-sm leading-7">{a.motivation}</p>}
                    {a.blocked_reasons.length > 0 && (
                      <p className="mt-2 text-xs text-danger">{a.blocked_reasons.map((r) => BLOCK_REASON[r] ?? r).join(" · ")}</p>
                    )}
                    {(a.status === "submitted" || a.status === "shortlisted") && seat.status === "open" && (
                      <div className="mt-3 flex gap-2">
                        <Button className="px-3 py-1.5 text-sm" disabled={a.blocked_reasons.length > 0} onClick={() => act(() => projects.select(a.id))}>
                          اختيار للمقعد
                        </Button>
                        <Button variant="ghost" className="px-3 py-1.5 text-sm" onClick={() => act(() => projects.reject(a.id, ""))}>
                          استبعاد
                        </Button>
                      </div>
                    )}
                  </li>
                ))}
              </ol>
            )}
          </Card>
        );
      })}
    </div>
  );
}
