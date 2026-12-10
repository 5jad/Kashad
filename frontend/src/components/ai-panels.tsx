"use client";

import { useEffect, useRef, useState } from "react";
import { Badge, Button, Card, ErrorText, Textarea } from "@/components/ui";
import { ApiError, aiApi, type AIPreReview, type AssistantState } from "@/lib/api";
import { t } from "@/lib/i18n";
import { formatDateTime } from "@/lib/projects";

const errorOf = (err: unknown) => (err instanceof ApiError ? err.message : t.genericError);

const SEVERITY: Record<string, { label: string; tone: "danger" | "muted" | "brand" }> = {
  critical: { label: "حرج", tone: "danger" },
  major: { label: "مهم", tone: "danger" },
  minor: { label: "بسيط", tone: "muted" },
  info: { label: "نصيحة", tone: "muted" },
};
const SKIP_REASON: Record<string, string> = {
  pr_outside_repo: "الـ PR مو على ريبو المشروع، فما انقرى.",
  github_disabled: "ربط GitHub مو مفعّل على هالخادم.",
  empty_diff: "الـ PR ما بي تغييرات تنقرى.",
};
const FAIL_REASON: Record<string, string> = {
  refused: "النموذج رفض يراجع هالتغييرات.",
  too_long: "التغييرات أكبر من اللي ينقرى مرة وحدة.",
  diff_too_large: "الـ PR كبير هواية. قسّمه لـ PRs أصغر.",
};

/** Claude's pre-review of the PR: advice for the programmer and the supervisor, never a decision. */
export function AIPreReviewCard({ taskId, taskStatus }: { taskId: string; taskStatus: string }) {
  const [reviews, setReviews] = useState<AIPreReview[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = reviews?.[0];
  const pending = latest?.status === "pending";

  useEffect(() => {
    aiApi.reviews(taskId).then(setReviews).catch(() => setReviews([]));
  }, [taskId, taskStatus]);

  useEffect(() => {
    if (!pending) return;
    const timer = setInterval(() => aiApi.reviews(taskId).then(setReviews).catch(() => undefined), 4000);
    return () => clearInterval(timer);
  }, [taskId, pending]);

  if (!latest) return null;
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-semibold">المراجعة الآلية</h2>
        <Badge tone="muted">الجولة {latest.round}</Badge>
        {latest.status === "done" && (
          <Badge tone={latest.verdict === "ready" ? "brand" : "danger"}>
            {latest.verdict === "ready" ? "ما بيها مشاكل كبيرة" : "بيها ملاحظات تستاهل تنصلح"}
          </Badge>
        )}
        <span className="text-xs text-muted">{formatDateTime(latest.created_at)}</span>
      </div>
      <p className="mt-1 text-xs text-muted">ملاحظات من الذكاء الاصطناعي قبل مراجعة المشرف. ممكن تغلط؛ القرار للمشرف.</p>

      {pending && <p className="mt-4 text-sm text-muted" role="status">نقرأ الـ PR هسه… تطلع النتيجة هنا خلال دقيقة تقريباً.</p>}
      {latest.status === "skipped" && <p className="mt-4 text-sm text-muted">{SKIP_REASON[latest.error] ?? "ما انطبقت المراجعة الآلية على هالتسليم."}</p>}
      {latest.status === "failed" && (
        <div className="mt-4 flex flex-wrap items-center gap-3 text-sm">
          <span className="text-muted">{FAIL_REASON[latest.error] ?? "ما اكتملت المراجعة الآلية."}</span>
          {taskStatus === "in_review" && (
            <Button
              variant="ghost"
              className="px-3 py-1.5 text-sm"
              onClick={async () => {
                setError(null);
                try {
                  await aiApi.retry(taskId);
                  setReviews(await aiApi.reviews(taskId));
                } catch (err) {
                  setError(errorOf(err));
                }
              }}
            >
              إعادة المحاولة
            </Button>
          )}
        </div>
      )}

      {latest.status === "done" && (
        <>
          <p className="mt-4 whitespace-pre-wrap leading-8">{latest.summary}</p>
          {latest.findings.length > 0 && (
            <ul className="mt-4 flex flex-col gap-3">
              {latest.findings.map((f, i) => (
                <li key={i} className="rounded-lg border border-line p-3">
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <Badge tone={SEVERITY[f.severity]?.tone ?? "muted"}>{SEVERITY[f.severity]?.label ?? f.severity}</Badge>
                    <span className="font-medium">{f.title}</span>
                    {f.file && (
                      <code dir="ltr" className="text-xs text-muted">
                        {f.file}
                        {f.line > 0 && `:${f.line}`}
                      </code>
                    )}
                  </div>
                  <p className="mt-2 whitespace-pre-wrap text-sm leading-7">{f.detail}</p>
                  {f.suggestion && <p className="mt-1 whitespace-pre-wrap text-sm leading-7 text-muted">💡 {f.suggestion}</p>}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {latest.skipped_files.length > 0 && (
        <p className="mt-3 text-xs text-muted">
          ما انرسلت هالملفات لأنها تشبه ملفات أسرار: <span dir="ltr">{latest.skipped_files.join(", ")}</span>. لا ترفع أسرار للريبو أبداً.
        </p>
      )}
      <ErrorText>{error}</ErrorText>
    </Card>
  );
}

/** The tutoring assistant: hints and explanations for the assignee, never the full solution. */
export function AssistantPanel({ taskId }: { taskId: string }) {
  const [state, setState] = useState<AssistantState | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    aiApi.assistant(taskId).then(setState).catch(() => setState(null));
  }, [taskId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "nearest" });
  }, [state?.messages.length, busy]);

  if (!state) return null;
  if (!state.enabled) return null;

  async function send() {
    const question = draft.trim();
    if (question.length < 2 || !state) return;
    setBusy(true);
    setError(null);
    setDraft("");
    const now = new Date().toISOString();
    setState((s) => s && { ...s, messages: [...s.messages, { role: "user", body: question, created_at: now }, { role: "assistant", body: "", created_at: now }] });
    try {
      await aiApi.ask(taskId, question, (chunk) =>
        setState((s) => {
          if (!s) return s;
          const messages = s.messages.slice();
          const last = messages[messages.length - 1];
          messages[messages.length - 1] = { ...last, body: last.body + chunk };
          return { ...s, messages };
        }),
      );
      setState(await aiApi.assistant(taskId));
    } catch (err) {
      setError(errorOf(err));
      setState(await aiApi.assistant(taskId).catch(() => state));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-semibold">المساعد التعليمي</h2>
        <span className="text-xs text-muted">باقيلك {state.left} من {state.limit} سؤال اليوم</span>
      </div>
      <p className="mt-1 text-xs leading-6 text-muted">
        يشرح ويعطيك تلميحات وخطوة جاية، بس ما يكتب الحل بدالك. للأسئلة عن متطلبات التاسك اسأل المشرف بالمحادثة.
      </p>
      <div className="mt-4 flex max-h-96 flex-col gap-3 overflow-y-auto" aria-live="polite">
        {state.messages.length === 0 && <p className="text-sm text-muted">مثلاً: «شنو معنى هالخطأ؟» أو «من وين أبدي بهالتاسك؟»</p>}
        {state.messages.map((m, i) => (
          <div
            key={i}
            className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-4 py-2 text-sm leading-7 ${
              m.role === "user" ? "self-start bg-brand/15" : "self-end border border-line bg-surface"
            }`}
          >
            {m.body || (busy && i === state.messages.length - 1 ? "…" : "")}
          </div>
        ))}
        <div ref={endRef} />
      </div>
      <form
        className="mt-4 flex flex-col gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void send();
        }}
      >
        <Textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          rows={2}
          maxLength={6000}
          placeholder="اكتب سؤالك، وتكدر تلصق رسالة الخطأ"
          aria-label="سؤالك للمساعد"
          disabled={busy || state.left === 0}
        />
        <div className="flex items-center gap-3">
          <Button type="submit" disabled={busy || state.left === 0 || draft.trim().length < 2}>{busy ? "يكتب…" : "اسأل"}</Button>
          <ErrorText>{error}</ErrorText>
        </div>
      </form>
    </Card>
  );
}
