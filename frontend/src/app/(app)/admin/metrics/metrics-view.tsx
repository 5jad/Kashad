"use client";

import { useEffect, useState } from "react";
import { BarList, Meter, StatTile } from "@/components/meters";
import { Badge, Card, ErrorText } from "@/components/ui";
import { ApiError, quality, type Metrics, type ReviewerQuality } from "@/lib/api";
import { t } from "@/lib/i18n";
import { DISPUTE_AGAINST, PROJECT_STATUS, formatDateTime, percent } from "@/lib/projects";

const AI_KIND: Record<string, string> = { pre_review: "مراجعة مسبقة", task_draft: "مسودة تاسكات", assistant: "المساعد التعليمي" };
const load = () => Promise.all([quality.metrics(), quality.reviewers()]);

export function MetricsView() {
  const [data, setData] = useState<{ m: Metrics; days: number; reviewers: ReviewerQuality[] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    load()
      .then(([m, reviewers]) => setData({ m: m.now, days: m.history.length, reviewers }))
      .catch((err) => setError(err instanceof ApiError ? err.message : t.genericError));
  }, []);

  if (!data) return error ? <ErrorText>{error}</ErrorText> : <p className="text-muted">{t.loading}</p>;
  const { m, reviewers } = data;
  const byStatus = Object.entries(m.projects.by_status)
    .map(([k, v]) => ({ name: PROJECT_STATUS[k] ?? k, value: v }))
    .sort((a, b) => b.value - a.value);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold">مقاييس المنصة</h1>
        <p className="mt-1 text-sm text-muted">
          محسوبة من السجلات فقط، ساعة {formatDateTime(m.generated_at)}. لقطة يومية محفوظة ({data.days} يوم لحد هسه).
        </p>
      </div>

      <section className="grid grid-cols-2 gap-3 md:grid-cols-4" aria-label="أرقام رئيسية">
        <StatTile label="مشاريع" value={m.projects.total} hint={`${m.projects.delivered} منها انسلّمت`} />
        <StatTile label="مكتملة ومغلقة" value={m.projects.closed} />
        <StatTile label="مبرمجين نشطين" value={m.programmers.active} hint={`من ${m.programmers.registered} مسجل`} />
        <StatTile label="نزاعات مفتوحة" value={m.disputes.open} hint={`${m.disputes.resolved} محسومة`} />
      </section>

      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <h2 className="font-semibold">رضا العملاء</h2>
          <div className="mt-4 flex flex-col gap-4">
            <Meter label="تقييمات إيجابية (4 فما فوق)" value={m.clients.positive_rate} note={`من ${m.clients.rated_projects} مشروع مقيّم`} />
            <Meter label="عملاء رجعوا بمشروع ثاني" value={m.clients.repeat_rate} note={`من ${m.clients.with_delivered_project} عميل استلم مشروع`} />
          </div>
        </Card>
        <Card>
          <h2 className="font-semibold">جودة التنفيذ</h2>
          <div className="mt-4 flex flex-col gap-4">
            <Meter label="اجتازت المراجعة من أول مرة" value={m.execution.first_pass_rate} />
            <Meter label="انسلّمت بالموعد" value={m.execution.on_time_rate} />
            <p className="text-sm">متوسط جولات المراجعة للتاسك: <strong>{m.execution.avg_review_rounds}</strong></p>
          </div>
        </Card>
        <Card>
          <h2 className="font-semibold">رحلة المبرمج</h2>
          <div className="mt-4">
            <BarList
              label="رحلة المبرمج"
              rows={[
                { name: "سجّل", value: m.programmers.registered },
                { name: "اجتاز التقييم", value: m.programmers.active },
                { name: "قدّم على مشروع", value: m.programmers.applied },
                { name: "انختار", value: m.programmers.selected },
                { name: "أخذ شهادة", value: m.programmers.certified },
              ]}
            />
          </div>
        </Card>
        <Card>
          <h2 className="font-semibold">المشاريع حسب الحالة</h2>
          <div className="mt-4"><BarList label="المشاريع حسب الحالة" rows={byStatus} /></div>
        </Card>
        <Card>
          <h2 className="font-semibold">المراجعة والتدقيق</h2>
          <div className="mt-4 flex flex-col gap-4">
            <Meter label="نسبة الاعتمادات المدققة" value={m.reviews.sample_rate} note={`${m.reviews.approvals} اعتماد · ${m.reviews.pending_audits} بانتظار التدقيق`} />
            <Meter label="التدقيق وافق الاعتماد" value={m.reviews.agree_rate} note={`${m.reviews.audited} تدقيق محسوم`} />
          </div>
        </Card>
        <Card>
          <h2 className="font-semibold">النزاعات المحسومة ضد</h2>
          <div className="mt-4">
            <BarList
              label="النزاعات المحسومة"
              rows={Object.entries(m.disputes.by_against).map(([k, v]) => ({ name: DISPUTE_AGAINST[k] ?? k, value: v }))}
            />
          </div>
          <p className="mt-4 text-xs text-muted">التحول لتوظيف ودخل المبرمجين ينحسبون بعد مرحلتي التوظيف والمال.</p>
        </Card>
      </div>

      {m.ai && (
        <Card>
          <h2 className="font-semibold">الذكاء الاصطناعي · آخر 30 يوم</h2>
          <div className="mt-4 grid gap-3 sm:grid-cols-3">
            <StatTile label="الكلفة" value={`$${m.ai.cost_usd_30d.toFixed(2)}`} />
            <StatTile label="الطلبات" value={m.ai.requests_30d} />
            <StatTile label="ما اكتملت" value={m.ai.failed_30d} hint="رفض، انقطاع أو خطأ" />
          </div>
          <div className="mt-5">
            <BarList
              label="الطلبات حسب الاستخدام"
              rows={Object.entries(m.ai.by_kind).map(([k, v]) => ({ name: AI_KIND[k] ?? k, value: v.requests }))}
            />
          </div>
        </Card>
      )}

      <Card>
        <h2 className="font-semibold">جودة المراجعين</h2>
        {reviewers.length === 0 ? (
          <p className="mt-3 text-sm text-muted">ماكو مراجعين مفعّلين.</p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-muted">
                <tr className="text-start">
                  <th className="py-2 text-start font-normal">المراجع</th>
                  <th className="py-2 text-start font-normal">الدرجة</th>
                  <th className="py-2 text-start font-normal">اعتمادات</th>
                  <th className="py-2 text-start font-normal">مدققة</th>
                  <th className="py-2 text-start font-normal">موافقة التدقيق</th>
                  <th className="py-2 text-start font-normal">تقييم العملاء</th>
                  <th className="py-2 text-start font-normal">نزاعات خسرها</th>
                  <th className="py-2 text-start font-normal">نسبة التدقيق</th>
                </tr>
              </thead>
              <tbody className="tabular-nums">
                {reviewers.map((r) => (
                  <tr key={r.reviewer_id} className="border-t border-line">
                    <td className="py-2">
                      {r.reviewer_name} {r.under_watch && <Badge tone="danger">تحت تدقيق كامل</Badge>}
                    </td>
                    <td className="py-2 font-semibold">{r.quality_score ?? "—"}</td>
                    <td className="py-2">{r.approvals_count}</td>
                    <td className="py-2">{r.audited_count}</td>
                    <td className="py-2">{percent(r.audit_agree_rate)}</td>
                    <td className="py-2">{r.avg_client_rating ?? "—"}</td>
                    <td className="py-2">{r.disputes_lost}</td>
                    <td className="py-2">{percent(r.audit_rate)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
