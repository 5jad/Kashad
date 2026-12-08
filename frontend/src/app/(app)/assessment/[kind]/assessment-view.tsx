"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, ButtonLink, Card, ErrorText, Field, Input, Textarea } from "@/components/ui";
import { ApiError, assessments, type AssessmentKind, type AssessmentState, type Attempt } from "@/lib/api";
import { t } from "@/lib/i18n";

const TITLES: Record<AssessmentKind, string> = { entry: "تقييم التسجيل", git: "تقييم Git" };
const fmt = (iso: string) => new Date(iso).toLocaleString("ar-IQ", { dateStyle: "medium", timeStyle: "short" });

export function AssessmentView({ kind }: { kind: AssessmentKind }) {
  const [state, setState] = useState<AssessmentState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => assessments.state(kind).then(setState), [kind]);

  useEffect(() => {
    void load();
  }, [load]);

  async function start() {
    setError(null);
    try {
      await assessments.start(kind);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  if (!state) return <p className="text-muted">{t.loading}</p>;
  const current = state.current;

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold">{TITLES[kind]}</h1>

      {current?.status === "in_progress" && <InProgress attempt={current} onDone={load} />}

      {current?.status === "submitted" && (
        <Card>
          <Badge tone="muted">بانتظار التصحيح</Badge>
          <p className="mt-4 leading-7 text-muted">سلّمت بتاريخ {fmt(current.submitted_at!)}. راح يوصلك الرد بعد ما يصححه المشرف.</p>
        </Card>
      )}

      {state.passed && (
        <Card>
          <Badge>اجتزت ✓</Badge>
          <p className="mt-4 leading-7 text-muted">
            {kind === "entry" ? "حسابك صار نشط. تكدر تقدّم على المشاريع لما تنفتح." : "صار تكدر تنضم للمشاريع الجماعية."}
          </p>
          {kind === "entry" && (
            <div className="mt-5"><ButtonLink href="/assessment/git" variant="ghost">التقييم الجاي: Git</ButtonLink></div>
          )}
        </Card>
      )}

      {!current && !state.passed && (
        <Card>
          {state.reason === "retry_later" && state.retry_at ? (
            <p className="leading-7 text-muted">تكدر تعيد التقييم بعد {fmt(state.retry_at)}.</p>
          ) : state.reason === "entry_required" ? (
            <p className="leading-7 text-muted">لازم تجتاز تقييم التسجيل أول.</p>
          ) : (
            <>
              <ul className="list-disc space-y-2 pe-5 leading-7 text-muted">
                <li>تنطيك المنصة تحدي واحد، ويبدي العد التنازلي أول ما تضغط «ابدأ».</li>
                <li>التحدي يظهر بس بعد البدء. اشتغل بمحررك، وارفع الكود على GitHub.</li>
                <li>إذا خلص الوقت بدون تسليم، تنحسب محاولة، وتنتظر 14 يوم قبل الإعادة.</li>
              </ul>
              <div className="mt-6 flex items-center gap-4">
                <Button onClick={start} disabled={!state.can_start}>ابدأ الآن</Button>
                <ErrorText>{error}</ErrorText>
              </div>
            </>
          )}
        </Card>
      )}

      {state.history.filter((a) => a.status === "graded" || a.status === "expired").map((a) => (
        <Card key={a.id} className="opacity-90">
          <div className="flex flex-wrap items-center gap-3">
            <Badge tone={a.passed ? "brand" : a.status === "expired" ? "muted" : "danger"}>
              {a.status === "expired" ? "انتهى الوقت" : a.passed ? "ناجح" : "ما اجتاز"}
            </Badge>
            {a.score != null && <span className="text-sm">الدرجة: {a.score}/100</span>}
            <span className="text-xs text-muted">{fmt(a.started_at)}</span>
          </div>
          {a.feedback && <p className="mt-4 whitespace-pre-wrap leading-7 text-muted">{a.feedback}</p>}
        </Card>
      ))}
    </div>
  );
}

function InProgress({ attempt, onDone }: { attempt: Attempt; onDone: () => Promise<unknown> }) {
  const remaining = useCountdown(attempt.deadline_at);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setPending(true);
    setError(null);
    try {
      await assessments.submit(attempt.id, String(f.get("answer_text")), String(f.get("repo_url") ?? ""));
      await onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
      await onDone();
    } finally {
      setPending(false);
    }
  }

  const minutes = Math.floor(remaining / 60);
  const seconds = remaining % 60;
  return (
    <>
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">{attempt.task?.title}</h2>
          <span dir="ltr" className={`font-display text-xl tabular-nums ${remaining < 300 ? "text-danger" : "text-brand"}`}>
            {String(minutes).padStart(2, "0")}:{String(seconds).padStart(2, "0")}
          </span>
        </div>
        <div className="mt-5 whitespace-pre-wrap leading-8">{attempt.task?.instructions}</div>
      </Card>
      <Card>
        <form onSubmit={onSubmit} className="flex flex-col gap-4">
          <Field label="رابط الريبو على GitHub (إذا التحدي يطلب كود)">
            <Input name="repo_url" type="url" dir="ltr" placeholder="https://github.com/..." />
          </Field>
          <Field label="جوابك">
            <Textarea name="answer_text" required maxLength={20000} rows={10} />
          </Field>
          <div className="flex items-center gap-4">
            <Button type="submit" disabled={pending}>{pending ? t.loading : "سلّم التقييم"}</Button>
            <ErrorText>{error}</ErrorText>
          </div>
        </form>
      </Card>
    </>
  );
}

function useCountdown(deadlineIso: string): number {
  const calc = useCallback(() => Math.max(0, Math.floor((new Date(deadlineIso).getTime() - Date.now()) / 1000)), [deadlineIso]);
  const [left, setLeft] = useState(calc);
  useEffect(() => {
    const id = window.setInterval(() => setLeft(calc()), 1000);
    return () => window.clearInterval(id);
  }, [calc]);
  return left;
}
