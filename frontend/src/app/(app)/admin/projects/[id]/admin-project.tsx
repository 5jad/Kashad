"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { PriceBreakdown } from "@/components/price-breakdown";
import { Badge, Button, Card, ErrorText, Field, Input, Textarea } from "@/components/ui";
import { ApiError, projects, type ProjectDetail, type Reviewer, type SeatInput } from "@/lib/api";
import { t } from "@/lib/i18n";
import { CATEGORY, DIFFICULTY, MODE, PROJECT_STATUS, formatMoney } from "@/lib/projects";

const selectCls = "rounded-lg border border-line bg-bg px-3 py-2";

function seatsFrom(p: ProjectDetail): SeatInput[] {
  if (p.seats.length) {
    return p.seats.map((s) => ({
      role_title: s.role_title,
      weight_percent: s.weight_percent,
      is_lead: s.is_lead,
      required_level: s.required_level,
      technologies: s.technologies.map((x) => x.slug),
      description: s.description,
    }));
  }
  const base = { is_lead: false, required_level: p.required_level, technologies: [], description: "" };
  return p.mode === "solo"
    ? [{ ...base, role_title: "مطوّر", weight_percent: 100 }]
    : [{ ...base, role_title: "فرونت إند", weight_percent: 50 }, { ...base, role_title: "باك إند", weight_percent: 50 }];
}

export function AdminProject({ id }: { id: string }) {
  const [p, setP] = useState<ProjectDetail | null>(null);
  const [seats, setSeats] = useState<SeatInput[]>([]);
  const [reviewers, setReviewers] = useState<Reviewer[]>([]);
  const [reviewerId, setReviewerId] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [seatMsg, setSeatMsg] = useState<string | null>(null);

  useEffect(() => {
    projects.get(id).then((d) => {
      setP(d);
      setSeats(seatsFrom(d));
    });
    projects.reviewers().then((r) => {
      setReviewers(r);
      if (r[0]) setReviewerId(r[0].id);
    });
  }, [id]);

  if (!p) return <p className="text-muted">{t.loading}</p>;
  const pending = p.status === "pending_review";
  const total = seats.reduce((a, s) => a + (Number(s.weight_percent) || 0), 0);

  function patchSeat(i: number, patch: Partial<SeatInput>) {
    setSeats((cur) => cur.map((s, j) => (j === i ? { ...s, ...patch } : s)));
    setSeatMsg(null);
  }

  async function saveSeats() {
    setError(null);
    try {
      const d = await projects.setSeats(p!.id, seats.map((s) => ({ ...s, weight_percent: Number(s.weight_percent) })));
      setP(d);
      setSeats(seatsFrom(d));
      setSeatMsg(t.saved);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  async function decide(decision: "approved" | "changes_requested" | "rejected") {
    setError(null);
    try {
      setP(await projects.decide(p!.id, { decision, note, reviewer_id: decision === "approved" ? reviewerId : null }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold">{p.title}</h1>
        <Badge>{PROJECT_STATUS[p.status] ?? p.status}</Badge>
        <Badge tone="muted">{CATEGORY[p.category]}</Badge>
        <Badge tone="muted">{MODE[p.mode]}</Badge>
        <Badge tone="muted">{DIFFICULTY[p.difficulty]}</Badge>
        {p.confidential && <Badge tone="danger">سري</Badge>}
      </div>

      <Card>
        <p className="text-sm text-muted">
          {p.organization_name ?? "كاشاد"} · {p.expected_duration_days} يوم · المستوى: {t.levels[p.required_level]}
        </p>
        <p className="mt-2 font-semibold">{p.summary}</p>
        <p className="mt-4 whitespace-pre-wrap leading-8">{p.description}</p>
        {p.requirements && <p className="mt-4 whitespace-pre-wrap leading-7 text-muted">{p.requirements}</p>}
        <div className="mt-4 flex flex-wrap gap-1.5">
          {p.technologies.map((x) => <span key={x.slug} dir="ltr" className="rounded-md bg-surface px-2 py-0.5 text-xs">{x.name}</span>)}
        </div>
        {p.price && <div className="mt-6 max-w-sm"><PriceBreakdown price={p.price} /></div>}
      </Card>

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-semibold">المقاعد</h2>
          <span className={`text-sm ${total === 100 ? "text-muted" : "text-danger"}`}>مجموع الأوزان: {total}%</span>
        </div>
        <div className="mt-4 flex flex-col gap-4">
          {seats.map((s, i) => (
            <div key={i} className="grid gap-3 rounded-lg border border-line p-3 md:grid-cols-[2fr_1fr_1fr_auto]">
              <Field label="الدور"><Input value={s.role_title} disabled={!pending} onChange={(e) => patchSeat(i, { role_title: e.target.value })} /></Field>
              <Field label="الوزن %"><Input type="number" min={1} max={100} dir="ltr" disabled={!pending} value={s.weight_percent} onChange={(e) => patchSeat(i, { weight_percent: Number(e.target.value) })} /></Field>
              <Field label="المستوى">
                <select className={selectCls} value={s.required_level} disabled={!pending} onChange={(e) => patchSeat(i, { required_level: e.target.value })}>
                  {Object.entries(t.levels).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </Field>
              <div className="flex items-end gap-3 pb-2">
                {p.mode === "team" && (
                  <label className="flex items-center gap-1 text-sm">
                    <input type="checkbox" checked={s.is_lead} disabled={!pending} onChange={(e) => patchSeat(i, { is_lead: e.target.checked })} className="accent-[var(--brand)]" />
                    قائد
                  </label>
                )}
                {pending && seats.length > 1 && (
                  <button type="button" className="text-sm text-danger" onClick={() => setSeats((c) => c.filter((_, j) => j !== i))}>حذف</button>
                )}
              </div>
              <div className="md:col-span-4">
                <Textarea rows={2} placeholder="نطاق شغل هالمقعد" value={s.description} disabled={!pending} onChange={(e) => patchSeat(i, { description: e.target.value })} />
              </div>
              {p.price && p.seats[i]?.amount != null && (
                <p className="text-xs text-muted md:col-span-4">حصة المقعد: {formatMoney(p.seats[i].amount!, p.price.currency)}</p>
              )}
            </div>
          ))}
        </div>
        {pending && (
          <div className="mt-4 flex flex-wrap items-center gap-3">
            {p.mode === "team" && seats.length < 5 && (
              <Button variant="ghost" onClick={() => setSeats((c) => [...c, { role_title: "", weight_percent: 0, is_lead: false, required_level: p.required_level, technologies: [], description: "" }])}>
                إضافة مقعد
              </Button>
            )}
            <Button onClick={saveSeats}>حفظ المقاعد</Button>
            {seatMsg && <span className="text-sm text-brand">{seatMsg}</span>}
          </div>
        )}
      </Card>

      {pending ? (
        <Card>
          <h2 className="font-semibold">القرار</h2>
          <div className="mt-4 flex flex-col gap-4">
            <Field label="المراجع المسؤول (للموافقة)">
              <select className={selectCls} value={reviewerId} onChange={(e) => setReviewerId(e.target.value)}>
                {reviewers.length === 0 && <option value="">ماكو مراجعين مفعّلين</option>}
                {reviewers.map((r) => <option key={r.id} value={r.id}>{r.full_name}</option>)}
              </select>
            </Field>
            <Field label="ملاحظة للعميل" hint="إلزامية عند طلب التعديل أو الرفض.">
              <Textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} maxLength={3000} />
            </Field>
            <div className="flex flex-wrap gap-3">
              <Button onClick={() => decide("approved")}>موافقة ونشر</Button>
              <Button variant="ghost" onClick={() => decide("changes_requested")}>طلب تعديل</Button>
              <Button variant="danger" onClick={() => decide("rejected")}>رفض</Button>
            </div>
          </div>
        </Card>
      ) : (
        <Card>
          <p className="text-muted">
            {p.reviewer_name && <>المراجع: {p.reviewer_name}. </>}
            {["open", "selecting", "in_progress"].includes(p.status) && (
              <Link href={`/review/projects/${p.id}`} className="text-brand underline">المتقدمين</Link>
            )}
          </p>
        </Card>
      )}
      <ErrorText>{error}</ErrorText>
    </div>
  );
}
