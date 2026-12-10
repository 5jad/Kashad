"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { EscrowPanel } from "@/components/escrow-panel";
import { PriceBreakdown } from "@/components/price-breakdown";
import { Badge, Button, Card, ErrorText } from "@/components/ui";
import { ApiError, projects, type ProjectDetail } from "@/lib/api";
import { t } from "@/lib/i18n";
import { PROJECT_STATUS } from "@/lib/projects";
import { ProjectForm } from "../project-form";

const EDITABLE = new Set(["draft", "changes_requested"]);
const NEXT_STEP: Record<string, string> = {
  draft: "لما تكمل التفاصيل، أرسله للمراجعة. الإدارة تراجعه وتقسمه لمقاعد.",
  pending_review: "الإدارة تراجع المشروع هسه. راح توصلك ملاحظاتها هنا.",
  changes_requested: "الإدارة طلبت تعديلات (شوف الملاحظات). عدّل وأرسله مرة ثانية.",
  rejected: "المشروع انرفض. شوف السبب بالملاحظات.",
  awaiting_deposit: "انقبل المشروع. يبقى تحوّلون مبلغه وتسجلون الوصل تحت؛ أول ما تتأكد الإدارة، ينتشر للمبرمجين.",
  open: "المشروع منشور والمبرمجين يقدمون عليه. المراجع يختار الأنسب لكل مقعد.",
  selecting: "المراجع يختار المبرمجين للمقاعد.",
  in_progress: "الفريق اكتمل والمشروع قيد التنفيذ. تكدر تتابع المراحل والتاسكات من «متابعة التنفيذ».",
  delivered: "انسلّم المشروع بعد المراجعة النهائية. افتح «متابعة التنفيذ» حتى تستلمه وتقيّم الفريق.",
  warranty: "استلمت المشروع. الفريق يصلّح أي خلل لغاية نهاية الضمان، بعدها تنتقل لك ملكية الريبو.",
  closed: "المشروع مكتمل ومُغلق.",
};

export function ManageProject({ id }: { id: string }) {
  const router = useRouter();
  const [p, setP] = useState<ProjectDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const load = useCallback(() => projects.get(id).then(setP), [id]);
  useEffect(() => {
    load().catch(() => router.replace("/client/projects"));
  }, [load, router]);

  if (!p) return <p className="text-muted">{t.loading}</p>;
  const editable = EDITABLE.has(p.status) && p.can_manage;

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold">{p.title}</h1>
        <Badge tone={p.status === "changes_requested" || p.status === "rejected" ? "danger" : "brand"}>
          {PROJECT_STATUS[p.status] ?? p.status}
        </Badge>
        {["in_progress", "at_risk", "final_review", "delivered", "rated", "warranty", "closed"].includes(p.status) && (
          <Link href={`/work/${p.id}`} className="text-sm text-brand underline">متابعة التنفيذ</Link>
        )}
        {["open", "selecting", "in_progress"].includes(p.status) && (
          <Link href={`/projects/${p.id}`} className="text-sm text-brand underline">صفحة المشروع العامة</Link>
        )}
      </div>
      <Card>
        <p className="leading-7 text-muted">{NEXT_STEP[p.status]}</p>
        {editable && (
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Button onClick={() => act(async () => setP(await projects.submit(p.id)))}>إرسال للمراجعة</Button>
            {p.status === "draft" && (
              <Button variant="danger" onClick={() => act(async () => { await projects.remove(p.id); router.push("/client/projects"); })}>
                حذف المسودة
              </Button>
            )}
          </div>
        )}
        <div className="mt-3"><ErrorText>{error}</ErrorText></div>
      </Card>
      {p.category === "paid" && !["draft", "pending_review", "changes_requested", "rejected"].includes(p.status) && (
        <EscrowPanel projectId={p.id} status={p.status} onChange={() => projects.get(p.id).then(setP)} />
      )}

      {p.review_notes.length > 0 && (
        <Card>
          <h2 className="font-semibold">ملاحظات الإدارة</h2>
          <ul className="mt-4 flex flex-col gap-3">
            {p.review_notes.map((n) => (
              <li key={n.created_at} className="rounded-lg border border-line p-3">
                <Badge tone={n.decision === "approved" ? "brand" : n.decision === "rejected" ? "danger" : "muted"}>
                  {n.decision === "approved" ? "موافقة" : n.decision === "rejected" ? "رفض" : "يحتاج تعديل"}
                </Badge>
                {n.note && <p className="mt-2 whitespace-pre-wrap leading-7">{n.note}</p>}
              </li>
            ))}
          </ul>
        </Card>
      )}

      {editable ? (
        <Card>
          <ProjectForm
            initial={p}
            submitLabel={t.save}
            onSave={async (input) => {
              // organization and category are fixed after creation
              const rest: Partial<typeof input> = { ...input };
              delete rest.organization_id;
              delete rest.category;
              setP(await projects.update(p.id, rest));
              setSaved(true);
            }}
          />
          {saved && <p className="mt-3 text-sm text-brand">{t.saved}</p>}
        </Card>
      ) : (
        <Card>
          <p className="whitespace-pre-wrap leading-8">{p.description}</p>
          {p.seats.length > 0 && (
            <div className="mt-6">
              <h2 className="font-semibold">المقاعد</h2>
              <ul className="mt-3 flex flex-col gap-2 text-sm">
                {p.seats.map((s) => (
                  <li key={s.id} className="flex justify-between rounded-lg border border-line px-4 py-2">
                    <span>{s.role_title} · {s.weight_percent}%</span>
                    <span className="text-muted">{s.status === "filled" ? "مشغول" : "مفتوح"}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {p.price && <div className="mt-6 max-w-sm"><PriceBreakdown price={p.price} /></div>}
          {p.reviewer_name && <p className="mt-4 text-sm text-muted">المراجع: {p.reviewer_name}</p>}
        </Card>
      )}
    </div>
  );
}
