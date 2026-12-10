"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AIPreReviewCard, AssistantPanel } from "@/components/ai-panels";
import { Badge, Button, Card, ErrorText, Field, Input, Textarea } from "@/components/ui";
import { ApiError, work, type TaskDetail } from "@/lib/api";
import { t } from "@/lib/i18n";
import { PRIORITY, TASK_STATUS, formatDate, formatDateTime } from "@/lib/projects";

export function TaskView({ id }: { id: string }) {
  const [task, setTask] = useState<TaskDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    work.task(id).then(setTask).catch((err) => setError(err instanceof ApiError ? err.message : t.genericError));
  }, [id]);

  async function act(fn: () => Promise<TaskDetail>) {
    setError(null);
    try {
      setTask(await fn());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  if (!task) return error ? <ErrorText>{error}</ErrorText> : <p className="text-muted">{t.loading}</p>;
  const mine = task.is_mine;
  const supervisor = task.my_role === "reviewer" || task.my_role === "admin";

  return (
    <div className="flex flex-col gap-6">
      <Link href={`/work/${task.project_id}`} className="text-sm text-muted hover:text-text">← {task.project_title}</Link>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold"><span className="text-muted">#{task.number}</span> {task.title}</h1>
        <Badge tone={task.status === "done" ? "brand" : task.status === "in_review" ? "danger" : "muted"}>{TASK_STATUS[task.status]}</Badge>
        <Badge tone="muted">أولوية {PRIORITY[task.priority]}</Badge>
        {task.due_date && <Badge tone="muted">الموعد {formatDate(task.due_date)}</Badge>}
      </div>

      <Card>
        <p className="whitespace-pre-wrap leading-8">{task.description || "بدون وصف."}</p>
        <p className="mt-4 text-sm text-muted">المكلّف: {task.assignees.map((a) => a.full_name).join("، ") || "—"}</p>
        {task.pr_url && (
          <p className="mt-2 text-sm">
            الـ PR: <a href={task.pr_url} target="_blank" rel="noopener noreferrer" dir="ltr" className="text-brand underline">{task.pr_url}</a>
          </p>
        )}
      </Card>

      {mine && task.status === "todo" && (
        <Card>
          <p className="text-sm leading-7 text-muted">ابدأ التاسك، واشتغل على فرع باسم:</p>
          <code dir="ltr" className="mt-2 block rounded bg-surface px-3 py-2 text-sm">git checkout -b {task.suggested_branch}</code>
          <div className="mt-4"><Button onClick={() => act(() => work.start(task.id))}>ابدأ الشغل</Button></div>
        </Card>
      )}

      {mine && task.status === "in_progress" && <SubmitForm task={task} onDone={setTask} />}

      {(mine || supervisor) && <AIPreReviewCard taskId={task.id} taskStatus={task.status} />}

      {supervisor && task.status === "in_review" && <ReviewForm task={task} onDone={setTask} />}

      {mine && task.status !== "done" && <AssistantPanel taskId={task.id} />}

      {task.reviews.length > 0 && (
        <Card>
          <h2 className="font-semibold">المراجعات</h2>
          <ul className="mt-4 flex flex-col gap-3">
            {task.reviews.map((r, i) => (
              <li key={i} className="rounded-lg border border-line p-3">
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <Badge tone={r.decision === "approved" ? "brand" : "danger"}>{r.decision === "approved" ? "معتمد" : "يحتاج تعديل"}</Badge>
                  <span className="text-muted">الجولة {r.round} · {r.reviewer_name} · {formatDateTime(r.created_at)}</span>
                  {r.rating != null && <span className="text-brand">{"★".repeat(r.rating)}</span>}
                </div>
                {r.comments && <p className="mt-2 whitespace-pre-wrap leading-7">{r.comments}</p>}
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Comments task={task} canPost={task.my_role !== "client"} onAdd={(c) => setTask({ ...task, comments: [...task.comments, c] })} />
      <ErrorText>{error}</ErrorText>
    </div>
  );
}

function SubmitForm({ task, onDone }: { task: TaskDetail; onDone: (t: TaskDetail) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  return (
    <Card>
      <h2 className="font-semibold">التسليم للمراجعة</h2>
      <p className="mt-2 text-sm leading-7 text-muted">
        ادفع شغلك على فرع <code dir="ltr">{task.suggested_branch}</code> وافتح Pull Request على main، وبعدها حط رابطه هنا.
      </p>
      <form
        className="mt-4 flex flex-col gap-3"
        onSubmit={async (e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          setPending(true);
          setError(null);
          try {
            onDone(await work.submit(task.id, { pr_url: String(f.get("pr_url")).trim(), note: String(f.get("note")) }));
          } catch (err) {
            setError(err instanceof ApiError ? err.message : t.genericError);
          } finally {
            setPending(false);
          }
        }}
      >
        <Field label="رابط الـ Pull Request">
          <Input name="pr_url" type="url" dir="ltr" defaultValue={task.pr_url} placeholder="https://github.com/.../pull/1" required />
        </Field>
        <Field label="ملاحظة للمشرف (اختياري)"><Textarea name="note" rows={3} placeholder="شنو سويت، وشنو تحب يركز عليه بالمراجعة" /></Field>
        <div className="flex items-center gap-3">
          <Button type="submit" disabled={pending}>{pending ? t.loading : "سلّم للمراجعة"}</Button>
          <ErrorText>{error}</ErrorText>
        </div>
      </form>
    </Card>
  );
}

function ReviewForm({ task, onDone }: { task: TaskDetail; onDone: (t: TaskDetail) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [comments, setComments] = useState("");
  const [rating, setRating] = useState(4);

  async function send(decision: "approved" | "changes_requested") {
    setError(null);
    try {
      onDone(await work.reviewTask(task.id, { decision, comments, rating: decision === "approved" ? rating : null }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  return (
    <Card>
      <h2 className="font-semibold">المراجعة (الجولة {task.review_round + 1})</h2>
      <p className="mt-2 text-sm leading-7 text-muted">
        افتح الـ PR وراجع الكود. إذا يحتاج تعديل، اكتب ملاحظات محددة يكدر يشتغل عليها. إذا تمام، قيّمه.
      </p>
      <div className="mt-4 flex flex-col gap-3">
        <Textarea rows={4} value={comments} onChange={(e) => setComments(e.target.value)} placeholder="ملاحظاتك للمبرمج" />
        <Field label="التقييم عند الاعتماد">
          <select value={rating} onChange={(e) => setRating(Number(e.target.value))} className="w-32 rounded-lg border border-line bg-bg px-3 py-2">
            {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{n} / 5</option>)}
          </select>
        </Field>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => send("approved")}>اعتماد</Button>
          <Button variant="ghost" onClick={() => send("changes_requested")}>يحتاج تعديل</Button>
        </div>
        <ErrorText>{error}</ErrorText>
      </div>
    </Card>
  );
}

function Comments({ task, canPost, onAdd }: {
  task: TaskDetail;
  canPost: boolean;
  onAdd: (c: TaskDetail["comments"][number]) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  return (
    <Card>
      <h2 className="font-semibold">النقاش</h2>
      <ul className="mt-4 flex flex-col gap-3">
        {task.comments.map((c) => (
          <li key={c.id} className="rounded-lg bg-surface p-3">
            <p className="text-xs text-muted">{c.author_name} · {formatDateTime(c.created_at)}</p>
            <p className="mt-1 whitespace-pre-wrap leading-7">{c.body}</p>
          </li>
        ))}
        {task.comments.length === 0 && <li className="text-sm text-muted">ماكو تعليقات.</li>}
      </ul>
      {canPost && (
        <form
          className="mt-4 flex flex-col gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const body = String(new FormData(form).get("body")).trim();
            if (!body) return;
            setError(null);
            try {
              onAdd(await work.comment(task.id, body));
              form.reset();
            } catch (err) {
              setError(err instanceof ApiError ? err.message : t.genericError);
            }
          }}
        >
          <Textarea name="body" rows={2} maxLength={5000} placeholder="اكتب سؤال أو تحديث…" />
          <div className="flex items-center gap-3">
            <Button type="submit" variant="ghost">إرسال</Button>
            <ErrorText>{error}</ErrorText>
          </div>
        </form>
      )}
    </Card>
  );
}

