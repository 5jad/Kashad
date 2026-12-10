"use client";

import { useEffect, useState } from "react";
import { Meter, StatTile } from "@/components/meters";
import { Badge, Card, ErrorText } from "@/components/ui";
import { ApiError, quality, type MyReviewerStats } from "@/lib/api";
import { t } from "@/lib/i18n";
import { formatDateTime, percent } from "@/lib/projects";

export function MyStats() {
  const [s, setS] = useState<MyReviewerStats | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    quality
      .mine()
      .then(setS)
      .catch((err) => setError(err instanceof ApiError ? err.message : t.genericError));
  }, []);

  if (!s) return error ? <ErrorText>{error}</ErrorText> : <p className="text-muted">{t.loading}</p>;
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold">درجة جودتي كمراجع</h1>
      {s.under_watch && (
        <Card className="border-danger/60">
          <p className="text-sm leading-7">
            درجتك نزلت تحت {s.threshold}، فكل اعتماداتك هسه تتدقق وما ينسند إلك مشروع جديد. ترجع طبيعي أول ما توصل{" "}
            {s.recover_at}.
          </p>
        </Card>
      )}
      <section className="grid grid-cols-2 gap-3 md:grid-cols-4" aria-label="أرقامي">
        <StatTile label="درجة الجودة" value={s.quality_score ?? "—"} hint={`الحد ${s.threshold} من 100`} />
        <StatTile label="اعتمادات" value={s.approvals_count} />
        <StatTile label="مدققة" value={s.audited_count} hint={`نسبة التدقيق عليك ${percent(s.audit_rate)}`} />
        <StatTile label="نزاعات خسرتها" value={s.disputes_lost} />
      </section>
      <Card>
        <div className="flex flex-col gap-4">
          <Meter label="التدقيق وافق اعتماداتك" value={s.audit_agree_rate} note="وزنها 60% من الدرجة" />
          <Meter
            label="تقييم العملاء لمشاريعك"
            value={s.avg_client_rating == null ? null : s.avg_client_rating / 5}
            note={`${s.avg_client_rating ?? "—"} من 5 · وزنها 25%`}
          />
          <p className="text-xs text-muted">والـ 15% الباقية تنقص بكل نزاع ينحسم ضدك.</p>
        </div>
      </Card>
      <Card>
        <h2 className="font-semibold">آخر نتائج التدقيق</h2>
        {s.recent_audits.length === 0 ? (
          <p className="mt-3 text-sm text-muted">ماكو تدقيقات محسومة بعد.</p>
        ) : (
          <ul className="mt-4 flex flex-col gap-2">
            {s.recent_audits.map((a) => (
              <li key={a.id} className="rounded-lg border border-line px-4 py-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={a.agrees ? "brand" : "danger"}>{a.agrees ? "موافق" : "غير موافق"}</Badge>
                  <span>{a.target_title}</span>
                  <span className="text-muted">· {a.project_title}</span>
                </div>
                {a.notes && <p className="mt-2 whitespace-pre-wrap">{a.notes}</p>}
                {a.decided_at && <p className="mt-1 text-xs text-muted">{formatDateTime(a.decided_at)}</p>}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
