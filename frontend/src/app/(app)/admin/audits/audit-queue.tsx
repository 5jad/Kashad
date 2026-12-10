"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText, Field, Textarea } from "@/components/ui";
import { ApiError, quality, type Audit } from "@/lib/api";
import { t } from "@/lib/i18n";
import { AUDIT_REASON, formatDateTime } from "@/lib/projects";

export function AuditQueue() {
  const [done, setDone] = useState(false);
  const [items, setItems] = useState<Audit[] | null>(null);

  useEffect(() => {
    quality.audits(done).then(setItems).catch(() => setItems([]));
  }, [done]);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">تدقيق المراجعات</h1>
          <p className="mt-1 text-sm text-muted">
            أول 5 اعتمادات لكل مراجع تتدقق كلها، بعدها 20% عشوائياً، والنسبة ما تنزل تحت 10%.
          </p>
        </div>
        <div role="tablist" className="flex gap-1 text-sm">
          {[false, true].map((d) => (
            <button
              key={String(d)}
              role="tab"
              aria-selected={done === d}
              onClick={() => {
                setItems(null);
                setDone(d);
              }}
              className={`rounded-lg px-3 py-1.5 ${done === d ? "bg-surface text-brand" : "text-muted hover:text-text"}`}
            >
              {d ? "المحسومة" : "بالانتظار"}
            </button>
          ))}
        </div>
      </div>
      {items === null && <p className="text-muted">{t.loading}</p>}
      {items?.length === 0 && (
        <Card><p className="text-sm text-muted">{done ? "ماكو تدقيقات محسومة بعد." : "ماكو اعتمادات بانتظار التدقيق."}</p></Card>
      )}
      {items?.map((a) => (
        <AuditCard key={a.id} a={a} onDone={(x) => setItems((xs) => (done ? xs : xs?.filter((i) => i.id !== x.id)) ?? null)} />
      ))}
    </div>
  );
}

function AuditCard({ a, onDone }: { a: Audit; onDone: (a: Audit) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function decide(agrees: boolean, form: HTMLFormElement) {
    setBusy(true);
    setError(null);
    try {
      onDone(await quality.decide(a.id, agrees, String(new FormData(form).get("notes") ?? "")));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-semibold">{a.target_title}</h2>
        <Badge tone="muted">{AUDIT_REASON[a.selected_reason]}</Badge>
        {a.agrees !== null && <Badge tone={a.agrees ? "brand" : "danger"}>{a.agrees ? "موافق" : "غير موافق"}</Badge>}
      </div>
      <p className="mt-1 text-sm text-muted">
        <Link href={`/work/${a.project_id}`} className="hover:text-brand">{a.project_title}</Link> · المراجع {a.reviewer_name} ·{" "}
        {formatDateTime(a.reviewed_at)}
      </p>
      <div className="mt-4 grid gap-3 text-sm md:grid-cols-2">
        <div className="rounded-lg bg-bg p-3">
          <p className="text-muted">ملاحظات المراجع</p>
          <p className="mt-1 whitespace-pre-wrap">{a.review_comments || "—"}</p>
          {a.review_rating != null && <p className="mt-2">التقييم: {a.review_rating}/5</p>}
        </div>
        <div className="flex flex-col gap-2 rounded-lg bg-bg p-3">
          <p className="text-muted">افحص بنفسك</p>
          {a.pr_url && (
            <a href={a.pr_url} target="_blank" rel="noopener noreferrer" dir="ltr" className="text-brand underline">{a.pr_url}</a>
          )}
          {a.task_id && <Link href={`/tasks/${a.task_id}`} className="text-brand underline">صفحة التاسك</Link>}
          <Link href={`/work/${a.project_id}`} className="text-brand underline">مساحة العمل</Link>
        </div>
      </div>
      {a.decided_at ? (
        <p className="mt-4 text-sm text-muted">
          {a.auditor_name} · {formatDateTime(a.decided_at)}
          {a.notes && <span className="mt-1 block whitespace-pre-wrap text-text">{a.notes}</span>}
        </p>
      ) : (
        <form className="mt-4 flex flex-col gap-3" onSubmit={(e) => e.preventDefault()}>
          <Field label="ملاحظات التدقيق" hint="مطلوبة إذا ما توافق على الاعتماد.">
            <Textarea name="notes" rows={2} maxLength={3000} />
          </Field>
          {error && <ErrorText>{error}</ErrorText>}
          <div className="flex flex-wrap gap-2">
            <Button type="button" disabled={busy} onClick={(e) => decide(true, e.currentTarget.form!)}>الاعتماد صحيح</Button>
            <Button type="button" variant="danger" disabled={busy} onClick={(e) => decide(false, e.currentTarget.form!)}>
              ما جان المفروض ينعتمد
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}
