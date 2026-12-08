"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText, Field, Input, Textarea } from "@/components/ui";
import { ApiError, assessments, type ReviewAttempt } from "@/lib/api";
import { t } from "@/lib/i18n";

const fmt = (iso: string) => new Date(iso).toLocaleString("ar-IQ", { dateStyle: "medium", timeStyle: "short" });

export function ReviewQueue() {
  const [tab, setTab] = useState<"submitted" | "graded">("submitted");
  const [list, setList] = useState<ReviewAttempt[] | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    assessments.reviewQueue(tab).then(setList).catch((err) => {
      setError(err instanceof ApiError ? err.message : t.genericError);
      setList([]);
    });
  }, [tab]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold">تصحيح التقييمات</h1>
      <div className="flex gap-2">
        <Button variant={tab === "submitted" ? "primary" : "ghost"} onClick={() => { setList(null); setTab("submitted"); }}>بانتظار التصحيح</Button>
        <Button variant={tab === "graded" ? "primary" : "ghost"} onClick={() => { setList(null); setTab("graded"); }}>المصححة</Button>
      </div>
      <ErrorText>{error}</ErrorText>
      {!list ? (
        <p className="text-muted">{t.loading}</p>
      ) : list.length === 0 ? (
        <Card><p className="text-muted">ماكو شي هنا حالياً.</p></Card>
      ) : (
        list.map((a) => (
          <Card key={a.id}>
            <button type="button" className="flex w-full flex-wrap items-center justify-between gap-3 text-start" onClick={() => setOpenId(openId === a.id ? null : a.id)}>
              <span className="font-semibold">{a.programmer_name} — {a.task_title}</span>
              <span className="flex items-center gap-2">
                <Badge tone="muted">{a.kind === "entry" ? "تسجيل" : "Git"}</Badge>
                {a.score != null && <Badge tone={a.passed ? "brand" : "danger"}>{a.score}/100</Badge>}
                {a.submitted_at && <span className="text-xs text-muted">{fmt(a.submitted_at)}</span>}
              </span>
            </button>
            {openId === a.id && <AttemptDetail attempt={a} onGraded={() => { setOpenId(null); load(); }} />}
          </Card>
        ))
      )}
    </div>
  );
}

function AttemptDetail({ attempt, onGraded }: { attempt: ReviewAttempt; onGraded: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function grade(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setPending(true);
    setError(null);
    try {
      await assessments.grade(attempt.id, {
        score: Number(f.get("score")),
        feedback: String(f.get("feedback")),
        skills: attempt.task_technologies.map((tech) => ({ technology: tech, score: Number(f.get(`skill:${tech}`)) / 100 })),
      });
      onGraded();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="mt-5 flex flex-col gap-5 border-t border-line pt-5">
      {attempt.grading_notes && (
        <div>
          <h3 className="text-sm font-semibold text-muted">ملاحظات التصحيح (للمشرف فقط)</h3>
          <p className="mt-2 whitespace-pre-wrap leading-7">{attempt.grading_notes}</p>
        </div>
      )}
      {attempt.repo_url && (
        <a href={attempt.repo_url} target="_blank" rel="noopener noreferrer nofollow" dir="ltr" className="text-brand underline">
          {attempt.repo_url}
        </a>
      )}
      <div>
        <h3 className="text-sm font-semibold text-muted">جواب المبرمج</h3>
        <p className="mt-2 whitespace-pre-wrap leading-7">{attempt.answer_text}</p>
      </div>

      {attempt.status === "graded" ? (
        <p className="whitespace-pre-wrap leading-7 text-muted">{attempt.feedback}</p>
      ) : (
        <form onSubmit={grade} className="flex flex-col gap-4">
          <Field label="الدرجة من 100" hint="النجاح من 60 فما فوق.">
            <Input name="score" type="number" min={0} max={100} required dir="ltr" className="max-w-32" />
          </Field>
          {attempt.task_technologies.length > 0 && (
            <div className="grid gap-3 md:grid-cols-3">
              {attempt.task_technologies.map((tech) => (
                <Field key={tech} label={`مستوى ${tech} (0–100)`}>
                  <Input name={`skill:${tech}`} type="number" min={0} max={100} required dir="ltr" />
                </Field>
              ))}
            </div>
          )}
          <Field label="ملاحظات للمبرمج" hint="كن محدد: شنو زين، وشنو يحتاج تحسين.">
            <Textarea name="feedback" required minLength={10} maxLength={5000} rows={5} />
          </Field>
          <div className="flex items-center gap-4">
            <Button type="submit" disabled={pending}>{pending ? t.loading : "اعتماد التصحيح"}</Button>
            <ErrorText>{error}</ErrorText>
          </div>
        </form>
      )}
    </div>
  );
}
