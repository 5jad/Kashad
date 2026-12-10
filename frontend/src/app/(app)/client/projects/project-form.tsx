"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useMe } from "@/components/app-shell";
import { PriceBreakdown } from "@/components/price-breakdown";
import { Button, ErrorText, Field, Input, Textarea } from "@/components/ui";
import { ApiError, catalog, money, orgs, type Organization, type PriceHint, type ProjectDetail, type ProjectInput, type Technology } from "@/lib/api";
import { t } from "@/lib/i18n";
import { CATEGORY, DIFFICULTY, MODE, formatMoney, fromMinor, splitPrice, toMinor } from "@/lib/projects";

const selectCls = "rounded-lg border border-line bg-bg px-3 py-2.5";

export function ProjectForm({ initial, onSave, submitLabel }: {
  initial?: ProjectDetail;
  onSave: (input: ProjectInput) => Promise<void>;
  submitLabel: string;
}) {
  const { me } = useMe();
  const isAdmin = me.roles.includes("admin");
  const [orgList, setOrgList] = useState<Organization[]>([]);
  const [techs, setTechs] = useState<Technology[]>([]);
  const [category, setCategory] = useState<ProjectInput["category"]>(initial?.category ?? (isAdmin && !me.roles.includes("client") ? "training" : "free"));
  const [currency, setCurrency] = useState<"IQD" | "USD">(initial?.price?.currency ?? "IQD");
  const [priceText, setPriceText] = useState(fromMinor(initial?.price?.total ?? null, initial?.price?.currency ?? null));
  const [selected, setSelected] = useState<string[]>(initial?.technologies.map((x) => x.slug) ?? []);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [pending, setPending] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);
  const [hint, setHint] = useState<PriceHint | null>(null);
  const [hinting, setHinting] = useState(false);
  const [hintError, setHintError] = useState<string | null>(null);

  async function suggestPrice() {
    if (!formRef.current) return;
    const f = new FormData(formRef.current);
    setHinting(true);
    setHintError(null);
    try {
      setHint(
        await money.priceHint({
          currency,
          difficulty: String(f.get("difficulty")),
          mode: String(f.get("mode")),
          expected_duration_days: Number(f.get("expected_duration_days")),
          seats: Math.max(initial?.seats.length ?? 0, 1),
          technologies: selected,
          title: String(f.get("title")),
          summary: String(f.get("summary")),
          description: String(f.get("description")),
        }),
      );
    } catch (err) {
      setHintError(err instanceof ApiError ? (err.status === 422 && !err.code?.startsWith("ai_") ? "اكتب العنوان والوصف (20 حرف على الأقل) أول." : err.message) : t.genericError);
    } finally {
      setHinting(false);
    }
  }

  useEffect(() => {
    catalog.technologies().then(setTechs);
    if (me.roles.includes("client")) orgs.mine().then(setOrgList);
  }, [me.roles]);

  const preview = useMemo(() => {
    const minor = toMinor(priceText, currency);
    return minor ? splitPrice(minor, currency) : null;
  }, [priceText, currency]);

  function toggle(slug: string) {
    setSelected((cur) => (cur.includes(slug) ? cur.filter((s) => s !== slug) : cur.length >= 12 ? cur : [...cur, slug]));
  }

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setPending(true);
    setError(null);
    setFieldErrors({});
    try {
      await onSave({
        organization_id: category === "training" ? null : String(f.get("organization_id") ?? "") || null,
        category,
        title: String(f.get("title")),
        summary: String(f.get("summary")),
        description: String(f.get("description")),
        requirements: String(f.get("requirements")),
        technologies: selected,
        difficulty: String(f.get("difficulty")),
        required_level: String(f.get("required_level")),
        mode: String(f.get("mode")),
        expected_duration_days: Number(f.get("expected_duration_days")),
        price_amount: category === "paid" ? toMinor(priceText, currency) : null,
        currency: category === "paid" ? currency : null,
        confidential: f.get("confidential") === "on",
      });
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
        const fields = (err.details?.fields ?? {}) as Record<string, string>;
        setFieldErrors(fields);
      } else setError(t.genericError);
    } finally {
      setPending(false);
    }
  }

  const categories = Object.entries(CATEGORY).filter(([k]) => k !== "training" || isAdmin);
  const grouped = techs.reduce<Record<string, Technology[]>>((acc, x) => ((acc[x.category] ??= []).push(x), acc), {});

  return (
    <form ref={formRef} onSubmit={submit} className="flex flex-col gap-5">
      <div className="grid gap-4 md:grid-cols-2">
        <Field label="نوع المشروع">
          <select value={category} onChange={(e) => setCategory(e.target.value as ProjectInput["category"])} className={selectCls} disabled={!!initial}>
            {categories.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        {category !== "training" && (
          <Field label="تنشر باسم" error={fieldErrors.organization_id}>
            <select name="organization_id" defaultValue={initial?.organization_id ?? orgList[0]?.id} key={orgList.length} className={selectCls} disabled={!!initial} required>
              {orgList.map((o) => <option key={o.id} value={o.id}>{o.name}{o.verified ? " ✓" : ""}</option>)}
            </select>
          </Field>
        )}
        <div className="md:col-span-2">
          <Field label="العنوان" error={fieldErrors.title}>
            <Input name="title" defaultValue={initial?.title} required minLength={5} maxLength={150} />
          </Field>
        </div>
        <div className="md:col-span-2">
          <Field label="ملخص بسطر واحد" hint="يظهر بقائمة المشاريع." error={fieldErrors.summary}>
            <Input name="summary" defaultValue={initial?.summary} required minLength={10} maxLength={300} />
          </Field>
        </div>
        <div className="md:col-span-2">
          <Field label="الوصف الكامل" hint="شنو المشكلة، شنو المطلوب بالضبط، ومن راح يستخدمه. 100 حرف على الأقل قبل الإرسال." error={fieldErrors.description}>
            <Textarea name="description" defaultValue={initial?.description} rows={8} maxLength={10000} />
          </Field>
        </div>
        <div className="md:col-span-2">
          <Field label="المتطلبات (اختياري)" hint="الشاشات، التقارير، القيود التقنية…">
            <Textarea name="requirements" defaultValue={initial?.requirements} rows={4} maxLength={5000} />
          </Field>
        </div>
        <Field label="طريقة العمل" hint="التعاوني: فريق من 2 لـ 5 مبرمجين بأدوار.">
          <select name="mode" defaultValue={initial?.mode ?? "solo"} className={selectCls}>
            {Object.entries(MODE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        <Field label="المدة المتوقعة (أيام)">
          <Input name="expected_duration_days" type="number" min={1} max={180} defaultValue={initial?.expected_duration_days ?? 21} required dir="ltr" />
        </Field>
        <Field label="الصعوبة">
          <select name="difficulty" defaultValue={initial?.difficulty ?? "beginner"} className={selectCls}>
            {Object.entries(DIFFICULTY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        <Field label="أقل مستوى للمبرمج">
          <select name="required_level" defaultValue={initial?.required_level ?? "beginner"} className={selectCls}>
            {Object.entries(t.levels).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
      </div>

      <Field label={`التقنيات (${selected.length}/12)`} error={fieldErrors.technologies}>
        <div className="flex flex-col gap-3 rounded-lg border border-line p-3">
          {Object.entries(grouped).map(([cat, list]) => (
            <div key={cat} className="flex flex-wrap gap-1.5">
              {list.map((x) => {
                const on = selected.includes(x.slug);
                return (
                  <button key={x.slug} type="button" aria-pressed={on} onClick={() => toggle(x.slug)} dir="ltr"
                    className={`rounded-md border px-2.5 py-1 text-xs transition ${on ? "border-brand bg-brand/15 text-brand" : "border-line text-muted hover:text-text"}`}>
                    {x.name}
                  </button>
                );
              })}
            </div>
          ))}
        </div>
      </Field>

      {category === "paid" && (
        <div className="grid gap-4 rounded-xl border border-line p-4 md:grid-cols-2">
          <div className="flex flex-col gap-4">
            <Field label="العملة">
              <select value={currency} onChange={(e) => setCurrency(e.target.value as "IQD" | "USD")} className={selectCls}>
                <option value="IQD">دينار عراقي</option>
                <option value="USD">دولار أمريكي</option>
              </select>
            </Field>
            <Field label="السعر الكلي" hint="يظهر للمبرمجين مع تقسيمه كامل. الإدارة تتأكد إنه فوق الحد الأدنى." error={fieldErrors.price_amount}>
              <Input value={priceText} onChange={(e) => setPriceText(e.target.value)} inputMode="decimal" dir="ltr" required />
            </Field>
            {me.roles.includes("client") && (
              <div className="flex flex-col gap-2">
                <div>
                  <Button type="button" variant="ghost" onClick={suggestPrice} disabled={hinting}>
                    {hinting ? "يحسب…" : "✨ اقترح سعر عادل"}
                  </Button>
                </div>
                {hintError && <ErrorText>{hintError}</ErrorText>}
                {hint && (
                  <div className="rounded-lg border border-line p-3 text-sm" data-testid="price-hint">
                    <p>
                      المدى المعقول: {formatMoney(hint.low, hint.currency)} – {formatMoney(hint.high, hint.currency)}
                      <span className="text-muted"> (الحد الأدنى {formatMoney(hint.floor, hint.currency)})</span>
                    </p>
                    <p className="mt-1 text-muted">{hint.reasoning}</p>
                    <div className="mt-2 flex items-center gap-2">
                      <Button type="button" onClick={() => setPriceText(fromMinor(hint.suggested, hint.currency))}>
                        استخدم {formatMoney(hint.suggested, hint.currency)}
                      </Button>
                      <span className="text-xs text-muted">اقتراح آلي؛ القرار إلكم.</span>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
          <div className="rounded-lg bg-surface p-4">
            {preview ? <PriceBreakdown price={preview} /> : <p className="text-sm text-muted">اكتب السعر حتى تشوف التقسيم.</p>}
          </div>
        </div>
      )}

      {category !== "training" && (
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" name="confidential" defaultChecked={initial?.confidential} className="mt-1 accent-[var(--brand)]" />
          مشروع سري: اسم الجهة يختفي من القائمة، والتفاصيل للمسجلين بس، والمبرمج يوافق على اتفاقية عدم إفصاح.
        </label>
      )}

      <div className="flex items-center gap-4">
        <Button type="submit" disabled={pending}>{pending ? t.loading : submitLabel}</Button>
        <ErrorText>{error}</ErrorText>
      </div>
    </form>
  );
}
