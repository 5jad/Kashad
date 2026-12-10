"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText, Field, Input } from "@/components/ui";
import { ApiError, talent, type Engagement, type Hire } from "@/lib/api";
import { t } from "@/lib/i18n";
import { formatDate } from "@/lib/projects";
import { ENGAGEMENT_KIND, ENGAGEMENT_STATUS, HIRE_STATUS } from "@/lib/talent";

const load = () => Promise.all([talent.engagements("programmer"), talent.hires("programmer")]);

export function MyRequests() {
  const [items, setItems] = useState<Engagement[] | null>(null);
  const [hires, setHires] = useState<Hire[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [reporting, setReporting] = useState<string | null>(null);

  const refresh = useCallback(() => load().then(([e, h]) => {
    setItems(e);
    setHires(h);
  }), []);
  useEffect(() => {
    refresh();
  }, [refresh]);

  async function run(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  async function report(e: React.FormEvent<HTMLFormElement>, engagementId: string) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    await run(() => talent.reportHire({
      engagement_id: engagementId,
      start_date: String(f.get("start_date")),
      role_title: String(f.get("role_title")),
      currency: "IQD",
    }));
    setReporting(null);
  }

  if (!items) return <p className="text-muted">{t.loading}</p>;
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold">طلبات الشركات</h1>
        <p className="mt-1 text-sm text-muted">
          الشركات تشوفك بدون اسم (مثل «مرشح #A7»). اسمك وإيميلك وروابطك ما تنكشف إلا للشركة اللي تقبل طلبها.
        </p>
      </div>
      {error && <ErrorText>{error}</ErrorText>}
      {items.length === 0 && <Card><p className="text-muted">ما وصلك طلب بعد. كمّل مشاريع ومسارات حتى تطلع بالبحث.</p></Card>}
      {items.map((e) => (
        <Card key={e.id} className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-semibold">{e.organization_name}</h2>
            {e.organization_verified && <Badge tone="muted">موثّقة</Badge>}
            <Badge>{ENGAGEMENT_KIND[e.kind]}</Badge>
            <Badge tone={e.status === "accepted" ? "brand" : "muted"}>{ENGAGEMENT_STATUS[e.status]}</Badge>
            {e.track_title && <span className="text-sm text-muted">عن مسار «{e.track_title}»</span>}
          </div>
          <p className="whitespace-pre-line">{e.message}</p>
          {e.status === "sent" && (
            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={() => run(() => talent.accept(e.id))}>أقبل وأكشف بياناتي</Button>
              <Button variant="ghost" onClick={() => run(() => talent.decline(e.id))}>أعتذر</Button>
              <span className="text-sm text-muted">ينتهي {formatDate(e.expires_at)}</span>
            </div>
          )}
          {e.status === "accepted" && !e.hire_id && (
            reporting === e.id ? (
              <form onSubmit={(ev) => report(ev, e.id)} className="grid gap-3 md:grid-cols-3">
                <Field label="المسمى الوظيفي"><Input name="role_title" required minLength={2} /></Field>
                <Field label="تاريخ بداية الدوام"><Input name="start_date" type="date" required /></Field>
                <div className="flex items-end gap-2">
                  <Button type="submit">بلّغ</Button>
                  <Button type="button" variant="ghost" onClick={() => setReporting(null)}>إلغاء</Button>
                </div>
              </form>
            ) : (
              <div>
                <Button variant="ghost" onClick={() => setReporting(e.id)}>انضميت لهالشركة؟ بلّغنا</Button>
              </div>
            )
          )}
          {e.hire_status && <p className="text-sm text-muted">التوظيف: {HIRE_STATUS[e.hire_status]}</p>}
        </Card>
      ))}

      {hires.length > 0 && (
        <section className="flex flex-col gap-3">
          <h2 className="text-lg font-semibold">توظيفاتي</h2>
          {hires.map((h) => (
            <Card key={h.id} className="flex flex-wrap items-center justify-between gap-2">
              <span>{h.role_title} — {h.organization_name} · من {formatDate(h.start_date)}</span>
              <Badge>{HIRE_STATUS[h.status]}</Badge>
            </Card>
          ))}
        </section>
      )}
    </div>
  );
}
