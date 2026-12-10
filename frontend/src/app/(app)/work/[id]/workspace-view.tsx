"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useMe } from "@/components/app-shell";
import { ClosingPanel } from "@/components/closing-panel";
import { DisputeBox } from "@/components/open-dispute";
import { ProjectChat } from "@/components/project-chat";
import { TeamPanel } from "@/components/team-panel";
import { Badge, Button, Card, ErrorText, Field, Input, Textarea } from "@/components/ui";
import { ApiError, aiApi, money, work, type Activity, type DraftTask, type WorkMilestone, type WorkTask, type Workspace } from "@/lib/api";
import { t } from "@/lib/i18n";
import { MILESTONE_STATUS, PRIORITY, PROJECT_STATUS, TASK_STATUS, formatDate, formatDateTime, formatMoney } from "@/lib/projects";

const fetchAll = (id: string) =>
  work.workspace(id).then(async (w) => [w, w.my_role === "client" ? [] : await work.activity(id)] as const);

export function WorkspaceView({ id }: { id: string }) {
  const { me } = useMe();
  const [ws, setWs] = useState<Workspace | null>(null);
  const [feed, setFeed] = useState<Activity[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<"milestones" | "board">("milestones");
  const [aiOn, setAiOn] = useState(false);

  const apply = useCallback(([w, a]: readonly [Workspace, Activity[]]) => {
    setWs(w);
    setFeed(a);
  }, []);
  const reload = useCallback(() => fetchAll(id).then(apply), [id, apply]);

  useEffect(() => {
    aiApi.status().then((r) => setAiOn(r.enabled)).catch(() => undefined);
  }, []);

  useEffect(() => {
    fetchAll(id)
      .then(apply)
      .catch((err) => setError(err instanceof ApiError ? err.message : t.genericError));
  }, [id, apply]);

  if (!ws) return error ? <ErrorText>{error}</ErrorText> : <p className="text-muted">{t.loading}</p>;
  const supervisor = ws.my_role === "reviewer" || ws.my_role === "admin";
  const working = ws.status === "in_progress" || ws.status === "at_risk";
  const allTasks = ws.milestones.flatMap((m) => m.tasks);
  const done = allTasks.filter((x) => x.status === "done").length;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold">{ws.title}</h1>
        <Badge>{PROJECT_STATUS[ws.status] ?? ws.status}</Badge>
      </div>

      <Card>
        <div className="grid gap-4 text-sm md:grid-cols-3">
          <div>
            <p className="text-muted">الفريق</p>
            <p className="mt-1">{ws.team.map((p) => p.full_name).join("، ") || "—"}</p>
          </div>
          <div>
            <p className="text-muted">المشرف</p>
            <p className="mt-1">{ws.reviewer_name ?? "—"}</p>
          </div>
          <div>
            <p className="text-muted">التقدم</p>
            <p className="mt-1">{done}/{allTasks.length} تاسكات منجزة</p>
            <div className="mt-2 h-1.5 rounded bg-surface">
              <div className="h-1.5 rounded bg-brand" style={{ width: `${allTasks.length ? (done / allTasks.length) * 100 : 0}%` }} />
            </div>
          </div>
        </div>
        {ws.my_role !== "client" && <RepoLine ws={ws} onChange={setWs} />}
        {ws.delivered_at && <p className="mt-4 text-sm text-brand">انسلّم المشروع بتاريخ {formatDate(ws.delivered_at)}.</p>}
      </Card>

      {ws.status === "at_risk" && <AtRisk projectId={ws.id} supervisor={supervisor} onDone={setWs} />}

      <ClosingPanel projectId={ws.id} status={ws.status} />

      {ws.milestones.length === 0 && (
        <Card>
          <p className="leading-7 text-muted">
            {supervisor ? "قسّم المشروع لمراحل، وكل مرحلة لتاسكات صغيرة واضحة." : "المشرف راح يقسم المشروع لمراحل وتاسكات قريباً."}
          </p>
        </Card>
      )}

      {ws.my_role !== "client" && <TeamPanel projectId={ws.id} onChange={reload} />}

      {allTasks.length > 0 && (
        <div className="flex gap-2" role="tablist" aria-label="عرض التاسكات">
          {(["milestones", "board"] as const).map((v) => (
            <button
              key={v}
              type="button"
              role="tab"
              aria-selected={view === v}
              onClick={() => setView(v)}
              className={`rounded-full border px-4 py-1.5 text-sm ${view === v ? "border-brand text-brand" : "border-line text-muted hover:text-text"}`}
            >
              {v === "milestones" ? "المراحل" : "لوحة التاسكات"}
            </button>
          ))}
        </div>
      )}

      {view === "board" && allTasks.length > 0 ? (
        <TaskBoard ws={ws} tasks={allTasks} working={working} onChange={reload} />
      ) : (
        ws.milestones.map((m) => (
          <MilestoneCard
            key={m.id}
            m={m}
            ws={ws}
            supervisor={supervisor && working}
            canAdd={ws.can_plan && working}
            aiOn={aiOn}
            onChange={reload}
          />
        ))
      )}

      {supervisor && working && <AddMilestone projectId={ws.id} isPaid={ws.category === "paid"} onDone={reload} />}
      {supervisor && ws.can_deliver && <Deliver projectId={ws.id} onDone={setWs} />}

      <ProjectChat projectId={ws.id} status={ws.status} myId={me.id} />

      <DisputeBox projectId={ws.id} status={ws.status} role={ws.my_role} />

      {ws.my_role !== "client" && (
        <Card>
          <h2 className="font-semibold">نشاط GitHub</h2>
          {feed.length === 0 ? (
            <p className="mt-3 text-sm text-muted">
              {ws.github_repo ? "ماكو نشاط بعد. الـ commits والـ PRs تظهر هنا تلقائياً." : "يظهر هنا بعد ربط الريبو."}
            </p>
          ) : (
            <ul className="mt-3 flex flex-col gap-2 text-sm">
              {feed.map((a, i) => (
                <li key={i} className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
                  <span>
                    <Badge tone="muted">{a.kind === "push" ? "commit" : a.kind === "review" ? "review" : `PR #${a.pr_number}`}</Badge>{" "}
                    <a href={a.url} target="_blank" rel="noopener noreferrer nofollow" dir="ltr" className="hover:text-brand">{a.title || a.sha}</a>
                    {a.task_number && <span className="text-muted"> · تاسك #{a.task_number}</span>}
                  </span>
                  <span dir="ltr" className="text-xs text-muted">@{a.actor_github} · {formatDateTime(a.occurred_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
    </div>
  );
}

function RepoLine({ ws, onChange }: { ws: Workspace; onChange: (w: Workspace) => void }) {
  const [error, setError] = useState<string | null>(null);
  if (ws.github_repo) {
    return (
      <p className="mt-4 text-sm">
        الريبو:{" "}
        <a href={`https://github.com/${ws.github_repo}`} target="_blank" rel="noopener noreferrer" dir="ltr" className="text-brand underline">
          github.com/{ws.github_repo}
        </a>
      </p>
    );
  }
  if (ws.my_role !== "admin") {
    return (
      <p className="mt-4 text-sm text-muted">
        {ws.github_enabled ? "الريبو قيد الإنشاء، والدعوة توصل على حساب GitHub المسجّل بملفك." : "الريبو ما مربوط بعد."}
      </p>
    );
  }
  return (
    <form
      className="mt-4 flex flex-wrap items-end gap-3"
      onSubmit={async (e) => {
        e.preventDefault();
        setError(null);
        try {
          onChange(await work.linkRepo(ws.id, String(new FormData(e.currentTarget).get("repo")).trim()));
        } catch (err) {
          setError(err instanceof ApiError ? err.message : t.genericError);
        }
      }}
    >
      <Field label="ربط ريبو يدوياً (owner/name)">
        <Input name="repo" dir="ltr" required pattern="[\w.\-]+/[\w.\-]+" placeholder="kashad-org/project" />
      </Field>
      <Button type="submit" variant="ghost">ربط</Button>
      <ErrorText>{error}</ErrorText>
    </form>
  );
}

function MilestoneCard({ m, ws, supervisor, canAdd, aiOn, onChange }: {
  m: WorkMilestone;
  ws: Workspace;
  supervisor: boolean;
  canAdd: boolean;
  aiOn: boolean;
  onChange: () => Promise<unknown>;
}) {
  const [adding, setAdding] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");

  async function review(decision: "approved" | "changes_requested") {
    setError(null);
    try {
      await work.reviewMilestone(m.id, { decision, comments: note });
      setNote("");
      await onChange();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  const closed = m.status === "approved" || m.status === "released";
  const payer = ws.category === "paid" && (ws.my_role === "client" || ws.my_role === "admin");

  async function release() {
    setError(null);
    try {
      await money.release(m.id);
      await onChange();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-muted">المرحلة {m.order}</span>
          <h2 className="font-semibold">{m.title}</h2>
          <Badge tone={closed ? "brand" : m.status === "in_review" ? "danger" : "muted"}>{MILESTONE_STATUS[m.status]}</Badge>
        </div>
        <span className="text-sm text-muted">
          {ws.category === "paid" && m.amount != null && `${formatMoney(m.amount, ws.currency)} · `}التسليم: {formatDate(m.due_date)}
        </span>
      </div>
      {payer && m.amount != null && m.status === "approved" && (
        <div className="mt-3 flex flex-wrap items-center gap-3 rounded-lg border border-brand/40 p-3">
          <p className="text-sm">المشرف اعتمد المرحلة. حرّروا مبلغها حتى يوصل للفريق.</p>
          <Button className="px-3 py-1.5 text-sm" onClick={release}>حرّر {formatMoney(m.amount, ws.currency)}</Button>
        </div>
      )}
      {m.description && <p className="mt-3 whitespace-pre-wrap text-sm leading-7 text-muted">{m.description}</p>}

      <ul className="mt-4 flex flex-col gap-2">
        {m.tasks.map((task) => (
          <li key={task.id}>
            <Link href={`/tasks/${task.id}`} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line px-4 py-3 hover:border-brand">
              <span>
                <span className="text-muted">#{task.number}</span> {task.title}
                {task.assignees.length > 0 && <span className="text-xs text-muted"> · {task.assignees.map((a) => a.full_name).join("، ")}</span>}
              </span>
              <span className="flex items-center gap-2 text-xs">
                {task.priority === "high" && <Badge tone="danger">{PRIORITY.high}</Badge>}
                <Badge tone={task.status === "done" ? "brand" : task.status === "in_review" ? "danger" : "muted"}>{TASK_STATUS[task.status]}</Badge>
              </span>
            </Link>
          </li>
        ))}
        {m.tasks.length === 0 && <li className="text-sm text-muted">ماكو تاسكات بعد.</li>}
      </ul>

      {canAdd && !closed && (
        <div className="mt-4">
          {adding ? (
            <AddTask ws={ws} milestoneId={m.id} onDone={async () => { setAdding(false); await onChange(); }} onCancel={() => setAdding(false)} />
          ) : drafting ? (
            <AIDraft ws={ws} milestoneId={m.id} onDone={async () => { setDrafting(false); await onChange(); }} onCancel={() => setDrafting(false)} />
          ) : (
            <div className="flex flex-wrap gap-2">
              <Button variant="ghost" className="px-3 py-1.5 text-sm" onClick={() => setAdding(true)}>إضافة تاسك</Button>
              {aiOn && <Button variant="ghost" className="px-3 py-1.5 text-sm" onClick={() => setDrafting(true)}>مسودة تاسكات بالذكاء الاصطناعي</Button>}
            </div>
          )}
        </div>
      )}

      {supervisor && m.status === "in_review" && (
        <div className="mt-5 flex flex-col gap-3 border-t border-line pt-4">
          <p className="text-sm">كل تاسكات المرحلة منجزة. راجع المرحلة ككل (تشتغل مع بعض؟) واعتمدها.</p>
          <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="ملاحظات (إلزامية عند طلب التعديل)" />
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => review("approved")}>اعتماد المرحلة</Button>
            <Button variant="ghost" onClick={() => review("changes_requested")}>تحتاج تعديل</Button>
          </div>
          <p className="text-xs text-muted">عند طلب التعديل، أضف تاسك للشي المطلوب حتى يشتغل عليه المبرمج.</p>
        </div>
      )}
      <ErrorText>{error}</ErrorText>
    </Card>
  );
}

function AddTask({ ws, milestoneId, onDone, onCancel }: {
  ws: Workspace;
  milestoneId: string;
  onDone: () => Promise<void>;
  onCancel: () => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const supervisor = ws.my_role === "reviewer" || ws.my_role === "admin";
  return (
    <form
      className="grid gap-3 rounded-lg border border-line p-4 md:grid-cols-3"
      onSubmit={async (e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        setError(null);
        try {
          await work.addTask(ws.id, {
            milestone_id: milestoneId,
            title: String(f.get("title")),
            description: String(f.get("description")),
            priority: String(f.get("priority")),
            ...(supervisor ? { weight: Number(f.get("weight")) } : {}),
            due_date: String(f.get("due_date")) || null,
            assignee_ids: f.getAll("assignee").map(String),
          });
          await onDone();
        } catch (err) {
          setError(err instanceof ApiError ? err.message : t.genericError);
        }
      }}
    >
      <div className="md:col-span-3"><Field label="عنوان التاسك"><Input name="title" required minLength={3} maxLength={150} /></Field></div>
      <div className="md:col-span-3">
        <Field label="الوصف" hint="شنو المطلوب بالضبط، ومتى يعتبر منجز.">
          <Textarea name="description" rows={4} maxLength={10000} />
        </Field>
      </div>
      <Field label="الأولوية">
        <select name="priority" defaultValue="medium" className="rounded-lg border border-line bg-bg px-3 py-2">
          {Object.entries(PRIORITY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </Field>
      {supervisor ? (
        <Field label="الحجم (الوزن)" hint="يحدد حصة المكلّف من النقاط.">
          <select name="weight" defaultValue="1" className="rounded-lg border border-line bg-bg px-3 py-2">
            <option value="1">صغير</option><option value="2">متوسط</option><option value="3">كبير</option>
          </select>
        </Field>
      ) : (
        <p className="self-end text-xs text-muted">الحجم (الوزن) يحدده المشرف.</p>
      )}
      <Field label="الموعد (اختياري)"><Input name="due_date" type="date" dir="ltr" /></Field>
      {ws.team.length > 1 && (
        <fieldset className="md:col-span-3">
          <legend className="text-sm">المكلّفين (فارغ = يبقى على اللوحة لأي واحد ياخذه)</legend>
          <div className="mt-2 flex flex-wrap gap-4 text-sm">
            {ws.team.map((p) => (
              <label key={p.id} className="flex items-center gap-2">
                <input type="checkbox" name="assignee" value={p.id} /> {p.full_name}
              </label>
            ))}
          </div>
        </fieldset>
      )}
      <div className="flex items-center gap-3 md:col-span-3">
        <Button type="submit">إضافة</Button>
        <Button type="button" variant="ghost" onClick={onCancel}>{t.cancel}</Button>
        <ErrorText>{error}</ErrorText>
      </div>
    </form>
  );
}

function AddMilestone({ projectId, isPaid, onDone }: { projectId: string; isPaid: boolean; onDone: () => Promise<unknown> }) {
  const [error, setError] = useState<string | null>(null);
  return (
    <Card>
      <h2 className="font-semibold">مرحلة جديدة</h2>
      <form
        className="mt-4 grid gap-3 md:grid-cols-2"
        onSubmit={async (e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const f = new FormData(form);
          setError(null);
          try {
            const amount = Number(f.get("amount"));
            await work.addMilestone(projectId, {
              title: String(f.get("title")),
              description: String(f.get("description")),
              due_date: String(f.get("due_date")),
              amount: isPaid && amount > 0 ? amount : null,
            });
            form.reset();
            await onDone();
          } catch (err) {
            setError(err instanceof ApiError ? err.message : t.genericError);
          }
        }}
      >
        <Field label="العنوان"><Input name="title" required minLength={3} maxLength={150} /></Field>
        <Field label="موعد التسليم"><Input name="due_date" type="date" required dir="ltr" /></Field>
        <div className="md:col-span-2"><Field label="الوصف (اختياري)"><Textarea name="description" rows={2} /></Field></div>
        {isPaid && <Field label="مبلغ المرحلة (بأصغر وحدة)" hint="مجموع المراحل ما يتجاوز سعر المشروع."><Input name="amount" type="number" min={1} dir="ltr" /></Field>}
        <div className="flex items-center gap-3 md:col-span-2">
          <Button type="submit">إضافة المرحلة</Button>
          <ErrorText>{error}</ErrorText>
        </div>
      </form>
    </Card>
  );
}

function Deliver({ projectId, onDone }: { projectId: string; onDone: (w: Workspace) => void }) {
  const [error, setError] = useState<string | null>(null);
  return (
    <Card>
      <h2 className="font-semibold">التسليم النهائي</h2>
      <p className="mt-2 text-sm leading-7 text-muted">كل المراحل معتمدة. بعد التسليم يستلم العميل ويبدأ الضمان؛ وصول المبرمجين للريبو يبقى للإصلاحات لغاية ما ينغلق المشروع، وبعدها تنتقل ملكية الريبو للعميل.</p>
      <form
        className="mt-4 flex flex-col gap-3"
        onSubmit={async (e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          setError(null);
          try {
            onDone(await work.deliver(projectId, { comments: String(f.get("comments")), rating: Number(f.get("rating")) }));
          } catch (err) {
            setError(err instanceof ApiError ? err.message : t.genericError);
          }
        }}
      >
        <Field label="ملخص المراجعة النهائية"><Textarea name="comments" rows={3} required minLength={10} /></Field>
        <Field label="تقييمك العام للشغل">
          <select name="rating" defaultValue="5" className="w-32 rounded-lg border border-line bg-bg px-3 py-2">
            {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{n} / 5</option>)}
          </select>
        </Field>
        <div className="flex items-center gap-3">
          <Button type="submit">تسليم المشروع</Button>
          <ErrorText>{error}</ErrorText>
        </div>
      </form>
    </Card>
  );
}

function AtRisk({ projectId, supervisor, onDone }: { projectId: string; supervisor: boolean; onDone: (w: Workspace) => void }) {
  const [error, setError] = useState<string | null>(null);
  return (
    <Card className="border-danger/60">
      <h2 className="font-semibold text-danger">المشروع متعثر</h2>
      <p className="mt-2 text-sm leading-7 text-muted">
        {supervisor
          ? "تأخر عن موعده أو ماكو نشاط عليه من أيام. تواصل ويا الفريق، وإذا اتفقتوا على خطة رجّعه للتنفيذ."
          : "المشروع تأخر أو ماكو نشاط عليه من أيام. كمّلوا الشغل، وإذا اكو مشكلة كتبوها للمشرف بالمحادثة."}
      </p>
      {supervisor && (
        <form
          className="mt-4 flex flex-col gap-3"
          onSubmit={async (e) => {
            e.preventDefault();
            setError(null);
            try {
              onDone(await work.resume(projectId, String(new FormData(e.currentTarget).get("note"))));
            } catch (err) {
              setError(err instanceof ApiError ? err.message : t.genericError);
            }
          }}
        >
          <Field label="شنو اتفقتوا؟">
            <Textarea name="note" rows={2} minLength={10} maxLength={1000} required />
          </Field>
          {error && <ErrorText>{error}</ErrorText>}
          <Button type="submit">رجوع للتنفيذ</Button>
        </form>
      )}
    </Card>
  );
}

const COLUMNS: WorkTask["status"][] = ["todo", "in_progress", "in_review", "done"];
const WEIGHT_LABEL: Record<number, string> = { 1: "صغير", 2: "متوسط", 3: "كبير" };

function TaskBoard({ ws, tasks, working, onChange }: {
  ws: Workspace;
  tasks: WorkTask[];
  working: boolean;
  onChange: () => Promise<unknown>;
}) {
  const [filter, setFilter] = useState<"all" | "mine" | "free">("all");
  const [error, setError] = useState<string | null>(null);
  const me = ws.my_programmer_id;
  const shown = tasks.filter((x) =>
    filter === "mine" ? x.assignees.some((a) => a.id === me) : filter === "free" ? x.assignees.length === 0 : true,
  );
  const filters = [
    ["all", "الكل"],
    ...(me ? [["mine", "تاسكاتي"]] : []),
    ["free", "بدون مكلّف"],
  ] as const;

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await onChange();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  return (
    <section aria-label="لوحة التاسكات" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        {filters.map(([k, label]) => (
          <button
            key={k}
            type="button"
            aria-pressed={filter === k}
            onClick={() => setFilter(k as typeof filter)}
            className={`rounded-full border px-3 py-1 ${filter === k ? "border-brand text-brand" : "border-line text-muted hover:text-text"}`}
          >
            {label}
          </button>
        ))}
        <ErrorText>{error}</ErrorText>
      </div>
      <div className="grid gap-3 md:grid-cols-4">
        {COLUMNS.map((col) => {
          const items = shown.filter((x) => x.status === col);
          return (
            <div key={col} className="rounded-2xl border border-line bg-surface/50 p-3">
              <h3 className="flex items-center justify-between text-sm font-semibold">
                {TASK_STATUS[col]} <span className="text-muted tabular-nums">{items.length}</span>
              </h3>
              <ul className="mt-3 flex flex-col gap-2">
                {items.map((task) => (
                  <li key={task.id} className="rounded-xl border border-line bg-bg p-3 text-sm">
                    <Link href={`/tasks/${task.id}`} className="hover:text-brand">
                      <span className="text-muted">#{task.number}</span> {task.title}
                    </Link>
                    <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                      <span>{WEIGHT_LABEL[task.weight]}</span>
                      {task.priority === "high" && <Badge tone="danger">{PRIORITY.high}</Badge>}
                      {task.due_date && <span>· {formatDate(task.due_date)}</span>}
                    </div>
                    {ws.can_plan && working && task.status !== "done" ? (
                      <select
                        aria-label={`المكلّف بالتاسك #${task.number}`}
                        className="mt-2 w-full rounded-lg border border-line bg-bg px-2 py-1 text-xs"
                        value={task.assignees.length === 1 ? task.assignees[0].id : task.assignees.length ? "many" : ""}
                        onChange={(e) =>
                          e.target.value !== "many" &&
                          act(() => work.updateTask(task.id, { assignee_ids: e.target.value ? [e.target.value] : [] }))
                        }
                      >
                        <option value="">بدون مكلّف</option>
                        {task.assignees.length > 1 && <option value="many">{task.assignees.map((a) => a.full_name).join("، ")}</option>}
                        {ws.team.map((p) => <option key={p.id} value={p.id}>{p.full_name}</option>)}
                      </select>
                    ) : (
                      <p className="mt-2 text-xs">{task.assignees.map((a) => a.full_name).join("، ") || <span className="text-muted">بدون مكلّف</span>}</p>
                    )}
                    {me && working && task.status === "todo" && task.assignees.length === 0 && (
                      <Button variant="ghost" className="mt-2 w-full px-2 py-1 text-xs" onClick={() => act(() => work.claim(task.id))}>
                        آخذه
                      </Button>
                    )}
                  </li>
                ))}
                {items.length === 0 && <li className="text-xs text-muted">—</li>}
              </ul>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function AIDraft({ ws, milestoneId, onDone, onCancel }: {
  ws: Workspace;
  milestoneId: string;
  onDone: () => Promise<void>;
  onCancel: () => void;
}) {
  const [draft, setDraft] = useState<{ tasks: DraftTask[]; notes: string } | null>(null);
  const [picked, setPicked] = useState<boolean[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const supervisor = ws.my_role === "reviewer" || ws.my_role === "admin";

  async function generate(notes: string) {
    setBusy(true);
    setError(null);
    try {
      const d = await aiApi.draft(ws.id, { milestone_id: milestoneId, notes });
      setDraft(d);
      setPicked(d.tasks.map(() => true));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    } finally {
      setBusy(false);
    }
  }

  async function addPicked() {
    if (!draft) return;
    setBusy(true);
    setError(null);
    try {
      for (const [i, task] of draft.tasks.entries()) {
        if (!picked[i]) continue;
        await work.addTask(ws.id, {
          milestone_id: milestoneId,
          title: task.title,
          description: task.seat ? `${task.description}\n\n(المقعد المقترح: ${task.seat})` : task.description,
          priority: task.priority,
          ...(supervisor ? { weight: task.weight } : {}),
          due_date: null,
        });
      }
      await onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line p-4">
      {!draft ? (
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            void generate(String(new FormData(e.currentTarget).get("notes") ?? ""));
          }}
        >
          <Field label="ملاحظات للمسودة (اختياري)" hint="شنو تركز عليه المرحلة، أو شي لازم ينتبهون إله. المسودة ما تنحفظ إلا تختار منها.">
            <Textarea name="notes" rows={2} maxLength={3000} />
          </Field>
          <div className="flex items-center gap-3">
            <Button type="submit" disabled={busy}>{busy ? "نجهز المسودة… (ممكن تاخذ دقيقة)" : "جهّز المسودة"}</Button>
            <Button type="button" variant="ghost" onClick={onCancel}>{t.cancel}</Button>
          </div>
        </form>
      ) : (
        <>
          <p className="text-sm text-muted">اختار التاسكات اللي تريدها. تنضاف بدون مكلّف، وتكدر تعدلها بعدين.{!supervisor && " الحجم يحدده المشرف."}</p>
          <ul className="flex flex-col gap-2">
            {draft.tasks.map((task, i) => (
              <li key={i} className="rounded-lg border border-line p-3 text-sm">
                <label className="flex items-start gap-3">
                  <input
                    type="checkbox"
                    className="mt-1.5"
                    checked={picked[i] ?? false}
                    onChange={(e) => setPicked((p) => p.map((v, j) => (j === i ? e.target.checked : v)))}
                  />
                  <span className="flex-1">
                    <span className="font-medium">{task.title}</span>
                    <span className="ms-2 text-xs text-muted">
                      {PRIORITY[task.priority]} · {WEIGHT_LABEL[task.weight]}
                      {task.seat && ` · ${task.seat}`}
                    </span>
                    <span className="mt-1 block whitespace-pre-wrap leading-6 text-muted">{task.description}</span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
          {draft.notes && <p className="rounded-lg bg-surface p-3 text-sm leading-7">ملاحظات: {draft.notes}</p>}
          <div className="flex flex-wrap items-center gap-3">
            <Button onClick={addPicked} disabled={busy || !picked.some(Boolean)}>
              إضافة المختار ({picked.filter(Boolean).length})
            </Button>
            <Button variant="ghost" onClick={onCancel}>{t.cancel}</Button>
          </div>
        </>
      )}
      <ErrorText>{error}</ErrorText>
      <p className="text-xs text-muted">مسودة من الذكاء الاصطناعي: راجعها قبل ما تضيفها.</p>
    </div>
  );
}
