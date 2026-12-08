"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Badge, Button, Card, ErrorText, Field, Input, Textarea } from "@/components/ui";
import { ApiError, catalog, profile, type MyProfile, type Technology } from "@/lib/api";
import { t } from "@/lib/i18n";

const CATEGORY: Record<string, string> = {
  frontend: "واجهات", backend: "باك إند", mobile: "موبايل", database: "قواعد بيانات",
  devops: "DevOps", data: "بيانات", tools: "أدوات",
};
const MAX_SKILLS = 15;

export function ProfileEditor() {
  const [p, setP] = useState<MyProfile | null>(null);
  const [techs, setTechs] = useState<Technology[]>([]);

  useEffect(() => {
    profile.get().then(setP);
    catalog.technologies().then(setTechs);
  }, []);

  if (!p) return <p className="text-muted">{t.loading}</p>;
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">ملفي</h1>
        <Link href={`/p/${p.public_slug}`} className="text-sm text-brand" target="_blank">
          شوف ملفك العام ↗
        </Link>
      </div>
      <DetailsForm p={p} onSaved={setP} />
      <SkillsPicker p={p} techs={techs} onSaved={setP} />
    </div>
  );
}

function DetailsForm({ p, onSaved }: { p: MyProfile; onSaved: (p: MyProfile) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [pending, setPending] = useState(false);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const year = String(f.get("graduation_year") ?? "").trim();
    setPending(true);
    setError(null);
    setSaved(false);
    try {
      onSaved(await profile.update({
        university: String(f.get("university")),
        graduation_year: year ? Number(year) : null,
        github_username: String(f.get("github_username")),
        bio: String(f.get("bio")),
        public_slug: String(f.get("public_slug")),
        is_public: f.get("is_public") === "on",
      }));
      setSaved(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    } finally {
      setPending(false);
    }
  }

  return (
    <Card>
      <form onSubmit={onSubmit} className="grid gap-4 md:grid-cols-2">
        <Field label="الجامعة / الكلية">
          <Input name="university" defaultValue={p.university} maxLength={150} />
        </Field>
        <Field label="سنة التخرج (أو المتوقعة)">
          <Input name="graduation_year" type="number" min={1980} max={2040} defaultValue={p.graduation_year ?? ""} dir="ltr" />
        </Field>
        <Field label="اسم المستخدم على GitHub">
          <Input name="github_username" defaultValue={p.github_username} dir="ltr" maxLength={39} />
        </Field>
        <Field label="رابط ملفك العام" hint="حروف إنكليزية صغيرة وأرقام وشرطة، 3–30 حرف.">
          <Input name="public_slug" defaultValue={p.public_slug} dir="ltr" pattern="[a-z0-9][a-z0-9\-]{1,28}[a-z0-9]" required />
        </Field>
        <div className="md:col-span-2">
          <Field label="نبذة عنك" hint="30 حرف على الأقل: شنو تعرف، وشنو تحب تشتغل عليه.">
            <Textarea name="bio" defaultValue={p.bio} maxLength={1000} />
          </Field>
        </div>
        <label className="flex items-center gap-2 text-sm md:col-span-2">
          <input type="checkbox" name="is_public" defaultChecked={p.is_public} className="accent-[var(--brand)]" />
          ملفي ظاهر للعامة والشركات
        </label>
        <div className="flex items-center gap-4 md:col-span-2">
          <Button type="submit" disabled={pending}>{pending ? t.loading : t.save}</Button>
          {saved && <span className="text-sm text-brand">{t.saved}</span>}
          <ErrorText>{error}</ErrorText>
        </div>
      </form>
    </Card>
  );
}

function SkillsPicker({ p, techs, onSaved }: { p: MyProfile; techs: Technology[]; onSaved: (p: MyProfile) => void }) {
  const initial = useMemo(() => p.skills.filter((s) => s.source === "self").map((s) => s.technology), [p.skills]);
  const verified = p.skills.filter((s) => s.source !== "self");
  const [picked, setPicked] = useState<string[]>(initial);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const byCategory = useMemo(() => {
    const groups: Record<string, Technology[]> = {};
    for (const tech of techs) (groups[tech.category] ??= []).push(tech);
    return groups;
  }, [techs]);

  function toggle(slug: string) {
    setSaved(false);
    setPicked((cur) => (cur.includes(slug) ? cur.filter((s) => s !== slug) : cur.length < MAX_SKILLS ? [...cur, slug] : cur));
  }

  async function save() {
    setError(null);
    try {
      onSaved(await profile.setSkills(picked));
      setSaved(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">التقنيات اللي تعرفها</h2>
        <span className="text-sm text-muted">{picked.length} / {MAX_SKILLS}</span>
      </div>
      <p className="mt-2 text-sm text-muted">
        هذي إقرار منك. التقنيات اللي يأكدها التقييم والمشاريع تظهر بشكل منفصل كـ «موثّقة».
      </p>
      {verified.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-2">
          {verified.map((s) => (
            <Badge key={s.technology}>✓ {s.name}{s.score != null && ` · ${Math.round(s.score * 100)}%`}</Badge>
          ))}
        </div>
      )}
      <div className="mt-6 flex flex-col gap-5">
        {Object.entries(byCategory).map(([cat, list]) => (
          <div key={cat}>
            <p className="mb-2 text-xs text-muted">{CATEGORY[cat] ?? cat}</p>
            <div className="flex flex-wrap gap-2" dir="ltr">
              {list.map((tech) => {
                const on = picked.includes(tech.slug);
                return (
                  <button
                    key={tech.slug}
                    type="button"
                    aria-pressed={on}
                    onClick={() => toggle(tech.slug)}
                    className={`rounded-full border px-3 py-1.5 text-sm transition ${
                      on ? "border-brand bg-brand/10 text-brand" : "border-line text-muted hover:text-text"
                    }`}
                  >
                    {tech.name}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>
      <div className="mt-6 flex items-center gap-4">
        <Button onClick={save}>{t.save}</Button>
        {saved && <span className="text-sm text-brand">{t.saved}</span>}
        <ErrorText>{error}</ErrorText>
      </div>
    </Card>
  );
}
