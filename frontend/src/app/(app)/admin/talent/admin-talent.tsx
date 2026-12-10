"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText, Field, Input, Textarea } from "@/components/ui";
import { ApiError, catalog, talent, type AdminTrack, type Hire, type LevelKey, type SkillRequest, type Technology, type Track } from "@/lib/api";
import { t } from "@/lib/i18n";
import { formatDate, formatMoney, PROJECT_STATUS } from "@/lib/projects";
import { HIRE_SOURCE, HIRE_STATUS, SKILL_REQUEST_STATUS, TRACK_STATUS } from "@/lib/talent";

const selectCls = "rounded-lg border border-line bg-bg px-3 py-2";
const NEXT_STATUS: Record<string, [Track["status"], string][]> = {
  designing: [["enrolling", "افتح التسجيل"], ["archived", "أرشف"]],
  enrolling: [["running", "ابدأ المسار"], ["designing", "رجّعه للتصميم"]],
  running: [["completed", "المسار خلص"]],
  completed: [["archived", "أرشف"]],
};
const HIRE_ACTIONS: Record<string, [string, string][]> = {
  fee_due: [["fee_paid", "انصرف الرسم"], ["waived", "إعفاء"]],
  replacement_requested: [["replaced", "انبدل"], ["fee_due", "رفض البديل"], ["waived", "إعفاء"]],
  disputed: [["confirmed", "ثبّت التوظيف"], ["waived", "إلغاء/إعفاء"]],
};

export function AdminTalent() {
  const [requests, setRequests] = useState<SkillRequest[] | null>(null);
  const [tracks, setTracks] = useState<AdminTrack[]>([]);
  const [hires, setHires] = useState<Hire[]>([]);
  const [techs, setTechs] = useState<Technology[]>([]);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(
    () =>
      Promise.all([talent.admin.requests(), talent.admin.tracks(), talent.admin.hires()]).then(([r, tr, h]) => {
        setRequests(r);
        setTracks(tr);
        setHires(h);
      }),
    [],
  );
  useEffect(() => {
    refresh();
    catalog.technologies().then(setTechs);
  }, [refresh]);

  async function run(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await refresh();
      return true;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
      return false;
    }
  }

  if (!requests) return <p className="text-muted">{t.loading}</p>;
  const pending = requests.filter((r) => r.status === "submitted");
  const approved = requests.filter((r) => r.status === "approved");

  return (
    <div className="flex flex-col gap-8">
      <h1 className="text-2xl font-bold">المسارات والتوظيف</h1>
      {error && <ErrorText>{error}</ErrorText>}

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">طلبات المهارات الجديدة ({pending.length})</h2>
        {pending.length === 0 && <p className="text-sm text-muted">ماكو طلبات تنتظر.</p>}
        {pending.map((r) => <RequestCard key={r.id} r={r} run={run} />)}
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">المسارات</h2>
        <NewTrack techs={techs} approved={approved} run={run} />
        {tracks.map((tr) => <TrackCard key={tr.id} tr={tr} approved={approved} run={run} />)}
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">التوظيفات</h2>
        {hires.length === 0 && <p className="text-sm text-muted">ماكو توظيفات.</p>}
        {hires.map((h) => <HireRow key={h.id} h={h} run={run} />)}
      </section>
    </div>
  );
}

type Run = (fn: () => Promise<unknown>) => Promise<boolean>;

function RequestCard({ r, run }: { r: SkillRequest; run: Run }) {
  const [note, setNote] = useState("");
  return (
    <Card className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{r.role_title}</h3>
        <span className="text-sm text-muted">— {r.organization_name} ({r.contact_name})</span>
      </div>
      <p className="text-sm text-muted">
        {r.technologies.join("، ")} · {t.levels[r.target_level]} · {r.expected_hires} توظيف خلال {r.timeframe_weeks} أسبوع
      </p>
      {r.scenarios && <p className="whitespace-pre-line text-sm">{r.scenarios}</p>}
      <Input placeholder="ملاحظة (إلزامية للرفض)" value={note} onChange={(e) => setNote(e.target.value)} />
      <div className="flex gap-2">
        <Button onClick={() => run(() => talent.admin.decide(r.id, true, note))}>قبول</Button>
        <Button variant="danger" onClick={() => run(() => talent.admin.decide(r.id, false, note))}>رفض</Button>
      </div>
    </Card>
  );
}

function NewTrack({ techs, approved, run }: { techs: Technology[]; approved: SkillRequest[]; run: Run }) {
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [reqs, setReqs] = useState<string[]>([]);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const ok = await run(() => talent.admin.createTrack({
      title: String(f.get("title")),
      description: String(f.get("description")),
      technologies: picked,
      target_level: String(f.get("target_level")) as LevelKey,
      request_ids: reqs,
    }));
    if (ok) {
      setOpen(false);
      setPicked([]);
      setReqs([]);
    }
  }

  if (!open) return <div><Button onClick={() => setOpen(true)}>مسار جديد</Button></div>;
  return (
    <Card>
      <form onSubmit={submit} className="flex flex-col gap-3">
        <Field label="العنوان"><Input name="title" required minLength={5} /></Field>
        <Field label="الوصف"><Textarea name="description" required minLength={20} rows={3} /></Field>
        <Field label="التقنيات">
          <div className="flex flex-wrap gap-2">
            {techs.map((tc) => (
              <label key={tc.slug} className="flex items-center gap-1 text-sm">
                <input type="checkbox" checked={picked.includes(tc.slug)} onChange={(e) => setPicked(e.target.checked ? [...picked, tc.slug] : picked.filter((s) => s !== tc.slug))} />
                {tc.name}
              </label>
            ))}
          </div>
        </Field>
        <Field label="المستوى المستهدف">
          <select name="target_level" className={selectCls}>
            {Object.entries(t.levels).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        {approved.length > 0 && (
          <Field label="طلبات المهارات المقبولة اللي يخدمها" hint="المقاعد = مجموع التوظيفات × 3">
            <div className="flex flex-col gap-1">
              {approved.map((r) => (
                <label key={r.id} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={reqs.includes(r.id)} onChange={(e) => setReqs(e.target.checked ? [...reqs, r.id] : reqs.filter((x) => x !== r.id))} />
                  {r.role_title} — {r.organization_name} ({r.expected_hires})
                </label>
              ))}
            </div>
          </Field>
        )}
        <div className="flex gap-2">
          <Button type="submit">أنشئ المسار</Button>
          <Button type="button" variant="ghost" onClick={() => setOpen(false)}>إلغاء</Button>
        </div>
      </form>
    </Card>
  );
}

function TrackCard({ tr, approved, run }: { tr: AdminTrack; approved: SkillRequest[]; run: Run }) {
  const [projectId, setProjectId] = useState("");
  const editable = tr.status === "designing" || tr.status === "enrolling";
  return (
    <Card className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{tr.title}</h3>
        <Badge tone="muted">{TRACK_STATUS[tr.status]}</Badge>
        <span className="text-sm text-muted">المقاعد {tr.taken}/{tr.seats}{tr.waitlist > 0 && ` · ${tr.waitlist} بالانتظار`}</span>
      </div>
      {tr.requests.length > 0 && (
        <p className="text-sm text-muted">يخدم: {tr.requests.map((r) => `${r.organization_name} (${SKILL_REQUEST_STATUS[r.status]})`).join("، ")}</p>
      )}
      {tr.first_look_until && <p className="text-sm text-muted">أولوية الشركات لحد {formatDate(tr.first_look_until)}</p>}
      <ol className="flex flex-col gap-1 text-sm">
        {tr.projects.map((p) => (
          <li key={p.project_id} className="flex items-center gap-2">
            <span>{p.order}. {p.title}</span>
            <span className="text-muted">({PROJECT_STATUS[p.status] ?? p.status})</span>
            {editable && <button className="text-danger" onClick={() => run(() => talent.admin.removeProject(tr.id, p.project_id))}>شيل</button>}
          </li>
        ))}
      </ol>
      {editable && (
        <div className="flex flex-wrap items-center gap-2">
          <Input placeholder="معرّف مشروع تدريبي أو مجاني" value={projectId} onChange={(e) => setProjectId(e.target.value.trim())} />
          <Button variant="ghost" onClick={() => run(() => talent.admin.addProject(tr.id, projectId, tr.projects.length + 1)).then((ok) => ok && setProjectId(""))}>أضف مشروع</Button>
        </div>
      )}
      {approved.length > 0 && tr.status !== "archived" && (
        <div className="flex flex-wrap gap-2">
          {approved.map((r) => (
            <Button key={r.id} variant="ghost" onClick={() => run(() => talent.admin.attach(tr.id, [r.id]))}>ضم «{r.role_title}»</Button>
          ))}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {(NEXT_STATUS[tr.status] ?? []).map(([to, label]) => (
          <Button key={to} variant={to === "archived" ? "ghost" : "primary"} onClick={() => run(() => talent.admin.setStatus(tr.id, to))}>{label}</Button>
        ))}
      </div>
    </Card>
  );
}

function HireRow({ h, run }: { h: Hire; run: Run }) {
  const [note, setNote] = useState("");
  const actions = HIRE_ACTIONS[h.status] ?? [];
  return (
    <Card className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{h.programmer_name} ← {h.organization_name}</h3>
        <Badge>{HIRE_STATUS[h.status]}</Badge>
        <Badge tone="muted">{HIRE_SOURCE[h.source]}</Badge>
      </div>
      <p className="text-sm text-muted">
        {h.role_title} · من {formatDate(h.start_date)}
        {h.fee_amount != null && ` · الرسم ${formatMoney(h.fee_amount, h.currency)} (خصم ${h.discount_percent}%)`}
        {h.fee_due_at && ` · يستحق ${formatDate(h.fee_due_at)}`}
      </p>
      {h.replacement_reason && <p className="text-sm">سبب طلب البديل: {h.replacement_reason}</p>}
      {h.admin_note && <p className="text-sm">ملاحظة: {h.admin_note}</p>}
      {actions.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <Input placeholder="ملاحظة" value={note} onChange={(e) => setNote(e.target.value)} />
          {actions.map(([to, label]) => (
            <Button key={to} variant="ghost" onClick={() => run(() => talent.admin.hireStatus(h.id, to, note))}>{label}</Button>
          ))}
        </div>
      )}
    </Card>
  );
}
