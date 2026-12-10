"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText, Field, Input, Textarea } from "@/components/ui";
import {
  ApiError,
  catalog,
  orgs,
  talent,
  type Candidate,
  type Engagement,
  type EngagementKind,
  type Hire,
  type LevelKey,
  type Organization,
  type SkillRequest,
  type Technology,
} from "@/lib/api";
import { t } from "@/lib/i18n";
import { formatDate, formatMoney } from "@/lib/projects";
import {
  BREAKDOWN,
  ENGAGEMENT_KIND,
  ENGAGEMENT_STATUS,
  HIRE_SOURCE,
  HIRE_STATUS,
  SKILL_REQUEST_STATUS,
} from "@/lib/talent";

type Tab = "requests" | "candidates" | "engagements" | "hires";
const TABS: [Tab, string][] = [
  ["requests", "طلبات المهارات"],
  ["candidates", "المرشحين"],
  ["engagements", "طلباتنا للمبرمجين"],
  ["hires", "التوظيفات"],
];

function message(err: unknown) {
  return err instanceof ApiError ? err.message : t.genericError;
}

export function TalentView() {
  const [orgList, setOrgList] = useState<Organization[] | null>(null);
  const [orgId, setOrgId] = useState("");
  const [tab, setTab] = useState<Tab>("requests");
  const [techs, setTechs] = useState<Technology[]>([]);
  const [requests, setRequests] = useState<SkillRequest[]>([]);
  const [engagements, setEngagements] = useState<Engagement[]>([]);
  const [hires, setHires] = useState<Hire[]>([]);

  const refresh = useCallback(
    () =>
      Promise.all([talent.mySkillRequests(), talent.engagements("organization"), talent.hires("organization")]).then(
        ([r, e, h]) => {
          setRequests(r);
          setEngagements(e);
          setHires(h);
        },
      ),
    [],
  );

  useEffect(() => {
    orgs.mine().then((list) => {
      setOrgList(list);
      if (list[0]) setOrgId(list[0].id);
    });
    catalog.technologies().then(setTechs);
    refresh();
  }, [refresh]);

  if (!orgList) return <p className="text-muted">{t.loading}</p>;
  if (orgList.length === 0)
    return (
      <Card>
        <p>تحتاج منظمة أولاً. <Link className="text-brand" href="/org">أنشئ منظمة</Link></p>
      </Card>
    );
  const org = orgList.find((o) => o.id === orgId) ?? orgList[0];
  const mine = <T extends { organization_id: string }>(xs: T[]) => xs.filter((x) => x.organization_id === org.id);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">المواهب والتوظيف</h1>
          <p className="mt-1 text-sm text-muted">
            اطلبوا المهارات اللي تحتاجونها، ونبني مسار مشاريع يجهّز مبرمجين إلها. تشوفون المرشحين بدون أسماء، وتنكشف بياناتهم لما يقبلون طلبكم.
          </p>
        </div>
        {orgList.length > 1 && (
          <select className="rounded-lg border border-line bg-bg px-3 py-2" value={org.id} onChange={(e) => setOrgId(e.target.value)}>
            {orgList.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
          </select>
        )}
      </div>
      {!org.verified && (
        <Card><p className="text-sm">منظمتكم بعدها مو موثّقة. تكدرون تطلبون مهارات وتتصفحون، بس التواصل ويا المبرمجين يحتاج توثيق الإدارة.</p></Card>
      )}
      <div className="flex flex-wrap gap-2 border-b border-line">
        {TABS.map(([key, label]) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === key ? "border-brand text-brand" : "border-transparent text-muted"}`}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === "requests" && <Requests org={org} techs={techs} requests={mine(requests)} onChange={refresh} />}
      {tab === "candidates" && <Candidates org={org} techs={techs} requests={mine(requests)} onSent={refresh} />}
      {tab === "engagements" && <Engagements items={mine(engagements)} onChange={refresh} />}
      {tab === "hires" && <Hires items={mine(hires)} onChange={refresh} />}
    </div>
  );
}

function TechPicker({ techs, value, onChange }: { techs: Technology[]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <div className="flex flex-wrap gap-2">
      {techs.map((tc) => {
        const on = value.includes(tc.slug);
        return (
          <button
            type="button"
            key={tc.slug}
            onClick={() => onChange(on ? value.filter((s) => s !== tc.slug) : [...value, tc.slug])}
            className={`rounded-full border px-3 py-1 text-sm ${on ? "border-brand bg-brand text-white" : "border-line text-muted"}`}
          >
            {tc.name}
          </button>
        );
      })}
    </div>
  );
}

function Requests({ org, techs, requests, onChange }: {
  org: Organization; techs: Technology[]; requests: SkillRequest[]; onChange: () => Promise<void>;
}) {
  const [picked, setPicked] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(requests.length === 0);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    setError(null);
    if (picked.length === 0) return setError("اختار تقنية وحدة على الأقل.");
    try {
      await talent.requestSkill({
        organization_id: org.id,
        technologies: picked,
        role_title: String(f.get("role_title")),
        target_level: String(f.get("target_level")) as LevelKey,
        expected_hires: Number(f.get("expected_hires")),
        timeframe_weeks: Number(f.get("timeframe_weeks")),
        scenarios: String(f.get("scenarios")),
      });
      form.reset();
      setPicked([]);
      setOpen(false);
      await onChange();
    } catch (err) {
      setError(message(err));
    }
  }

  return (
    <div className="flex flex-col gap-4">
      {open ? (
        <Card>
          <form onSubmit={submit} className="flex flex-col gap-4">
            <h2 className="font-semibold">طلب مهارة جديد</h2>
            <Field label="المسمى الوظيفي"><Input name="role_title" required minLength={3} placeholder="مثلاً: مطور Django مبتدئ" /></Field>
            <Field label="التقنيات المطلوبة"><TechPicker techs={techs} value={picked} onChange={setPicked} /></Field>
            <div className="grid gap-3 md:grid-cols-3">
              <Field label="المستوى">
                <select name="target_level" className="w-full rounded-lg border border-line bg-bg px-3 py-2">
                  {Object.entries(t.levels).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </Field>
              <Field label="كم شخص ناوين توظفون؟"><Input name="expected_hires" type="number" min={1} max={50} defaultValue={1} required /></Field>
              <Field label="خلال كم أسبوع؟"><Input name="timeframe_weeks" type="number" min={2} max={52} defaultValue={8} required /></Field>
            </div>
            <Field label="أمثلة من الشغل الفعلي (اختياري)" hint="نستعملها نبني مشاريع المسار قريبة من شغلكم.">
              <Textarea name="scenarios" rows={4} maxLength={5000} />
            </Field>
            {error && <ErrorText>{error}</ErrorText>}
            <div className="flex gap-2">
              <Button type="submit">أرسل الطلب</Button>
              {requests.length > 0 && <Button type="button" variant="ghost" onClick={() => setOpen(false)}>إلغاء</Button>}
            </div>
          </form>
        </Card>
      ) : (
        <div><Button onClick={() => setOpen(true)}>طلب مهارة جديد</Button></div>
      )}
      {requests.map((r) => (
        <Card key={r.id} className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-semibold">{r.role_title}</h3>
            <Badge tone={r.status === "rejected" ? "danger" : "brand"}>{SKILL_REQUEST_STATUS[r.status]}</Badge>
          </div>
          <p className="text-sm text-muted">
            {r.technologies.join("، ")} · {t.levels[r.target_level]} · {r.expected_hires} توظيف خلال {r.timeframe_weeks} أسبوع
          </p>
          {r.admin_note && <p className="text-sm">ملاحظة الإدارة: {r.admin_note}</p>}
          {r.track_id && (
            <Link className="text-sm text-brand" href={`/tracks/${r.track_id}`}>مسار «{r.track_title}» ←</Link>
          )}
        </Card>
      ))}
    </div>
  );
}

function CandidateCard({ c, org, trackId, onSent }: { c: Candidate; org: Organization; trackId?: string; onSent: () => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setError(null);
    try {
      await talent.engage({
        organization_id: org.id,
        candidate: c.token,
        kind: String(f.get("kind")) as EngagementKind,
        message: String(f.get("message")),
        ...(trackId ? { track_id: trackId } : {}),
      });
      setSent(true);
      setOpen(false);
      await onSent();
    } catch (err) {
      setError(message(err));
    }
  }

  return (
    <Card className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="font-semibold">{c.label}</h3>
          <Badge tone="muted">{t.levels[c.level]}</Badge>
          {c.track_status === "completed" && <Badge>أكمل المسار</Badge>}
          {c.track_status === "enrolled" && <Badge tone="muted">بالمسار {c.track_done}/{c.track_total}</Badge>}
        </div>
        <span className="text-2xl font-bold text-brand">{Math.round(c.score * 100)}</span>
      </div>
      <div className="grid gap-1 text-sm">
        {Object.entries(c.breakdown).map(([k, v]) => (
          <div key={k} className="flex items-center gap-2">
            <span className="w-28 text-muted">{BREAKDOWN[k] ?? k}</span>
            <div className="h-1.5 flex-1 rounded bg-surface">
              <div className="h-full rounded bg-brand" style={{ width: `${Math.round(v * 100)}%` }} />
            </div>
          </div>
        ))}
      </div>
      <p className="text-sm text-muted">
        {c.projects_completed} مشاريع مكتملة{c.avg_rating != null && ` · تقييم المشرفين ${c.avg_rating}/5`}
        {c.technologies.length > 0 && ` · ${c.technologies.join("، ")}`}
      </p>
      {sent ? (
        <p className="text-sm text-brand">انرسل الطلب ✓</p>
      ) : open ? (
        <form onSubmit={send} className="flex flex-col gap-3">
          <Field label="نوع الطلب">
            <select name="kind" className="w-full rounded-lg border border-line bg-bg px-3 py-2">
              {Object.entries(ENGAGEMENT_KIND).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Field>
          <Field label="رسالتكم للمبرمج"><Textarea name="message" rows={3} minLength={20} maxLength={3000} required /></Field>
          {error && <ErrorText>{error}</ErrorText>}
          <div className="flex gap-2">
            <Button type="submit">أرسل</Button>
            <Button type="button" variant="ghost" onClick={() => setOpen(false)}>إلغاء</Button>
          </div>
        </form>
      ) : (
        <div><Button variant="ghost" onClick={() => setOpen(true)} disabled={!org.verified}>أرسل طلب تواصل</Button></div>
      )}
    </Card>
  );
}

function Candidates({ org, techs, requests, onSent }: {
  org: Organization; techs: Technology[]; requests: SkillRequest[]; onSent: () => Promise<void>;
}) {
  const tracks = Array.from(new Map(requests.filter((r) => r.track_id).map((r) => [r.track_id!, r.track_title!])));
  const [source, setSourceState] = useState<string>(tracks[0]?.[0] ?? "search");
  const [list, setList] = useState<Candidate[] | null>(source === "search" ? [] : null);
  const [picked, setPicked] = useState<string[]>([]);
  const [level, setLevel] = useState("");
  const [error, setError] = useState<string | null>(null);

  const run = useCallback(async (fn: () => Promise<Candidate[]>) => {
    setError(null);
    setList(null);
    try {
      setList(await fn());
    } catch (err) {
      setError(message(err));
      setList([]);
    }
  }, []);

  function setSource(next: string) {
    setError(null);
    setList(next === "search" ? [] : null);
    setSourceState(next);
  }

  useEffect(() => {
    if (source === "search") return;
    talent
      .trackCandidates(source, org.id)
      .then(setList)
      .catch((err) => {
        setError(message(err));
        setList([]);
      });
  }, [source, org.id]);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-2">
        {tracks.map(([id, title]) => (
          <Button key={id} variant={source === id ? "primary" : "ghost"} onClick={() => setSource(id)}>مسار «{title}»</Button>
        ))}
        <Button variant={source === "search" ? "primary" : "ghost"} onClick={() => setSource("search")}>بحث عام</Button>
      </div>
      {source === "search" && (
        <Card className="flex flex-col gap-3">
          <Field label="التقنيات"><TechPicker techs={techs} value={picked} onChange={setPicked} /></Field>
          <div className="flex flex-wrap items-end gap-3">
            <Field label="المستوى">
              <select value={level} onChange={(e) => setLevel(e.target.value)} className="rounded-lg border border-line bg-bg px-3 py-2">
                <option value="">الكل</option>
                {Object.entries(t.levels).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </Field>
            <Button onClick={() => run(() => talent.search(org.id, picked, level))}>ابحث</Button>
          </div>
          <p className="text-xs text-muted">خريجو مسارات شركات ثانية ما يطلعون هنا خلال أول 30 يوم بعد المسار.</p>
        </Card>
      )}
      {error && <ErrorText>{error}</ErrorText>}
      {list === null ? (
        <p className="text-muted">{t.loading}</p>
      ) : list.length === 0 ? (
        source !== "search" && <Card><p className="text-muted">ماكو مسجلين بالمسار بعد.</p></Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {list.map((c) => (
            <CandidateCard key={c.token} c={c} org={org} trackId={source !== "search" ? source : undefined} onSent={onSent} />
          ))}
        </div>
      )}
    </div>
  );
}

function Engagements({ items, onChange }: { items: Engagement[]; onChange: () => Promise<void> }) {
  const [error, setError] = useState<string | null>(null);
  const [reporting, setReporting] = useState<string | null>(null);

  async function run(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      setReporting(null);
      await onChange();
    } catch (err) {
      setError(message(err));
    }
  }

  function report(e: React.FormEvent<HTMLFormElement>, id: string) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    run(() => talent.reportHire({
      engagement_id: id,
      start_date: String(f.get("start_date")),
      role_title: String(f.get("role_title")),
      currency: f.get("currency") === "USD" ? "USD" : "IQD",
    }));
  }

  if (items.length === 0) return <Card><p className="text-muted">ما أرسلتوا طلبات بعد. ابدوا من تبويب المرشحين.</p></Card>;
  return (
    <div className="flex flex-col gap-3">
      {error && <ErrorText>{error}</ErrorText>}
      {items.map((e) => (
        <Card key={e.id} className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-semibold">{e.contact ? e.contact.full_name : e.candidate_label}</h3>
            <Badge>{ENGAGEMENT_KIND[e.kind]}</Badge>
            <Badge tone={e.status === "accepted" ? "brand" : "muted"}>{ENGAGEMENT_STATUS[e.status]}</Badge>
            {e.hire_status && <Badge tone="muted">{HIRE_STATUS[e.hire_status]}</Badge>}
          </div>
          {e.contact && (
            <p className="text-sm">
              <a className="text-brand" href={`mailto:${e.contact.email}`}>{e.contact.email}</a>
              {" · "}<Link className="text-brand" href={`/p/${e.contact.public_slug}`}>البروفايل</Link>
              {e.contact.github_username && <>{" · "}GitHub: {e.contact.github_username}</>}
            </p>
          )}
          {e.response_note && <p className="text-sm text-muted">رده: {e.response_note}</p>}
          {e.status === "sent" && (
            <div className="flex items-center gap-3">
              <span className="text-sm text-muted">ينتهي {formatDate(e.expires_at)}</span>
              <Button variant="ghost" onClick={() => run(() => talent.withdraw(e.id))}>اسحب الطلب</Button>
            </div>
          )}
          {e.status === "accepted" && !e.hire_id && (reporting === e.id ? (
            <form onSubmit={(ev) => report(ev, e.id)} className="grid gap-3 md:grid-cols-4">
              <Field label="المسمى الوظيفي"><Input name="role_title" required minLength={2} /></Field>
              <Field label="بداية الدوام"><Input name="start_date" type="date" required /></Field>
              <Field label="عملة الرسم">
                <select name="currency" className="w-full rounded-lg border border-line bg-bg px-3 py-2">
                  <option value="IQD">دينار</option>
                  <option value="USD">دولار</option>
                </select>
              </Field>
              <div className="flex items-end gap-2">
                <Button type="submit">سجّل التوظيف</Button>
                <Button type="button" variant="ghost" onClick={() => setReporting(null)}>إلغاء</Button>
              </div>
            </form>
          ) : (
            <div><Button variant="ghost" onClick={() => setReporting(e.id)}>وظّفتوه؟ سجّلوا التوظيف</Button></div>
          ))}
        </Card>
      ))}
    </div>
  );
}

function Hires({ items, onChange }: { items: Hire[]; onChange: () => Promise<void> }) {
  const [error, setError] = useState<string | null>(null);
  const [noteFor, setNoteFor] = useState<{ id: string; kind: "dispute" | "replacement" } | null>(null);

  async function run(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      setNoteFor(null);
      await onChange();
    } catch (err) {
      setError(message(err));
    }
  }

  function sendNote(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!noteFor) return;
    const note = String(new FormData(e.currentTarget).get("note"));
    const { id, kind } = noteFor;
    run(() => (kind === "dispute" ? talent.disputeHire(id, note) : talent.replacement(id, note)));
  }

  if (items.length === 0) return <Card><p className="text-muted">ماكو توظيفات مسجلة.</p></Card>;
  const today = new Date().toISOString().slice(0, 10);
  return (
    <div className="flex flex-col gap-3">
      {error && <ErrorText>{error}</ErrorText>}
      {items.map((h) => (
        <Card key={h.id} className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-semibold">{h.programmer_name} — {h.role_title}</h3>
            <Badge>{HIRE_STATUS[h.status]}</Badge>
            <Badge tone="muted">{HIRE_SOURCE[h.source]}</Badge>
          </div>
          <p className="text-sm text-muted">
            بداية الدوام {formatDate(h.start_date)} · المستوى {t.levels[h.level_at_hire]}
            {h.guarantee_ends_at && ` · الضمان لحد ${formatDate(h.guarantee_ends_at)}`}
          </p>
          {h.fee_amount != null && h.base_fee != null && (
            <p className="text-sm">
              رسم التوظيف: <span className="font-semibold">{formatMoney(h.fee_amount, h.currency)}</span>
              {h.discount_percent > 0 && ` (الأساسي ${formatMoney(h.base_fee, h.currency)}، خصم ${h.discount_percent}%`}
              {h.discount_percent > 0 && h.fee_breakdown.own_track && "، منه 10% لأنه من مساركم"}
              {h.discount_percent > 0 && ")"}
              {h.fee_due_at && ` · يستحق ${formatDate(h.fee_due_at)}`}
            </p>
          )}
          {h.status === "reported" && h.reported_by_programmer && (
            <div className="flex gap-2">
              <Button onClick={() => run(() => talent.confirmHire(h.id))}>أكد التوظيف</Button>
              <Button variant="ghost" onClick={() => setNoteFor({ id: h.id, kind: "dispute" })}>اعتراض</Button>
            </div>
          )}
          {(h.status === "fee_due" || h.status === "fee_paid") && h.guarantee_ends_at && h.guarantee_ends_at >= today && (
            <div><Button variant="ghost" onClick={() => setNoteFor({ id: h.id, kind: "replacement" })}>اطلب بديل (ضمن الضمان)</Button></div>
          )}
          {noteFor?.id === h.id && (
            <form onSubmit={sendNote} className="flex flex-col gap-2">
              <Textarea name="note" rows={3} minLength={20} required placeholder={noteFor.kind === "dispute" ? "ليش تعترضون؟" : "شنو صار؟"} />
              <div className="flex gap-2">
                <Button type="submit">أرسل</Button>
                <Button type="button" variant="ghost" onClick={() => setNoteFor(null)}>إلغاء</Button>
              </div>
            </form>
          )}
        </Card>
      ))}
    </div>
  );
}
