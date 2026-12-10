"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Card, ErrorText } from "@/components/ui";
import { ApiError, progress, type Progress } from "@/lib/api";
import { t } from "@/lib/i18n";
import { CATEGORY, formatDate } from "@/lib/projects";

const REQUIREMENT: Record<string, string> = {
  points: "النقاط",
  projects: "مشاريع مكتملة",
  team_projects: "مشاريع فريق",
  avg: "معدل تقييم المشرف",
  disputes_lost: "نزاعات خسرها فريقك (لازم صفر)",
};
const KIND: Record<string, string> = {
  project: "إكمال مشروع",
  review: "مراجعة",
  review_penalty: "خصم مراجعة",
  withdrawal_penalty: "انسحاب",
  disappearance_penalty: "اختفاء",
  redemption: "صرف",
  manual: "تعديل إداري",
};

export function MyProgress() {
  const [p, setP] = useState<Progress | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    progress
      .mine()
      .then(setP)
      .catch((err) => setError(err instanceof ApiError ? err.message : t.genericError));
  }, []);

  if (!p) return error ? <ErrorText>{error}</ErrorText> : <p className="text-muted">{t.loading}</p>;

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold">نقاطي وشهاداتي</h1>

      <Card>
        <div className="flex flex-wrap items-end gap-6">
          <div>
            <p className="text-sm text-muted">المستوى</p>
            <p className="mt-1 text-xl font-bold">{t.levels[p.level] ?? p.level}</p>
          </div>
          <div>
            <p className="text-sm text-muted">مجموع النقاط</p>
            <p className="mt-1 text-xl font-bold">{p.total_points}</p>
          </div>
          <div>
            <p className="text-sm text-muted">مشاريع مكتملة</p>
            <p className="mt-1 text-xl font-bold">{p.stats.projects}</p>
          </div>
        </div>

        {p.next_level ? (
          <div className="mt-6">
            <p className="text-sm">
              حتى توصل لمستوى <strong>{t.levels[p.next_level]}</strong> تحتاج:
            </p>
            <ul className="mt-3 flex flex-col gap-3">
              {p.requirements.map((r) => {
                const have = r.have ?? 0;
                const pct = r.key === "disputes_lost" ? (r.met ? 100 : 0) : Math.min(100, (have / r.needed) * 100);
                return (
                  <li key={r.key} className="text-sm">
                    <div className="flex justify-between">
                      <span>{r.met ? "✓ " : ""}{REQUIREMENT[r.key] ?? r.key}</span>
                      <span className="text-muted" dir="ltr">{r.have ?? "—"} / {r.needed}</span>
                    </div>
                    <div className="mt-1 h-1.5 rounded bg-surface">
                      <div className={`h-1.5 rounded ${r.met ? "bg-brand" : "bg-brand/50"}`} style={{ width: `${pct}%` }} />
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        ) : (
          <p className="mt-6 text-sm text-brand">وصلت لأعلى مستوى. 👏</p>
        )}
      </Card>

      <Card>
        <h2 className="font-semibold">الشهادات</h2>
        {p.certificates.length === 0 ? (
          <p className="mt-3 text-sm text-muted">لسه ماكو شهادات. أول مشروع تكمله يطلعلك شهادة بعد انتهاء الضمان.</p>
        ) : (
          <ul className="mt-4 flex flex-col gap-2">
            {p.certificates.map((c) => (
              <li key={c.verification_code} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line px-4 py-3">
                <div>
                  <p className="font-semibold">{c.public_title}</p>
                  <p className="text-xs text-muted">
                    {c.role_title} · {CATEGORY[c.category] ?? c.category} · {formatDate(c.completed_on)} · {c.points} نقطة
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  {c.revoked && <Badge tone="danger">ملغاة</Badge>}
                  <Link className="text-sm text-brand underline" href={`/verify/${c.verification_code}`}>عرض وطباعة</Link>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card>
        <h2 className="font-semibold">سجل النقاط</h2>
        {p.entries.length === 0 ? (
          <p className="mt-3 text-sm text-muted">ماكو حركات بعد.</p>
        ) : (
          <ul className="mt-4 flex flex-col gap-2">
            {p.entries.map((e) => (
              <li key={e.id} className="rounded-lg border border-line px-4 py-3 text-sm">
                <div className="flex flex-wrap justify-between gap-2">
                  <span>{KIND[e.kind] ?? e.kind}{e.project_title && ` — ${e.project_title}`}</span>
                  <span className={e.points >= 0 ? "font-semibold text-brand" : "font-semibold text-danger"} dir="ltr">
                    {e.points >= 0 ? "+" : ""}{e.points}
                  </span>
                </div>
                {e.kind === "project" && e.breakdown.base != null && (
                  <p className="mt-2 text-xs leading-6 text-muted" dir="ltr">
                    {e.breakdown.base} × {e.breakdown.time} (time) × {e.breakdown.quality} (quality)
                    {e.breakdown.share !== 1 && ` × ${e.breakdown.share} (share)`}
                    {e.breakdown.team_bonus !== 1 && ` × ${e.breakdown.team_bonus} (team)`}
                    {e.breakdown.first_pass && ` × ${e.breakdown.first_pass_bonus} (first pass)`} = {e.breakdown.points}
                  </p>
                )}
                {e.note && <p className="mt-1 text-xs text-muted">{e.note}</p>}
                <p className="mt-1 text-xs text-muted">{formatDate(e.created_at)}</p>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
