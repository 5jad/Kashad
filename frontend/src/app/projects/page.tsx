import type { Metadata } from "next";
import Link from "next/link";
import { ProjectCard } from "@/components/project-card";
import { PublicHeader } from "@/components/public-header";
import type { ProjectCard as Card, Technology } from "@/lib/api";
import { CATEGORY, DIFFICULTY, MODE } from "@/lib/projects";
import { serverGet } from "@/lib/server-api";

export const metadata: Metadata = {
  title: "المشاريع",
  description: "مشاريع حقيقية للمبرمجين المبتدئين تحت إشراف ومراجعة.",
};

const FILTERS = ["category", "difficulty", "mode", "tech"] as const;

export default async function ProjectsPage({ searchParams }: PageProps<"/projects">) {
  const sp = await searchParams;
  const query = new URLSearchParams();
  for (const key of FILTERS) {
    const v = sp[key];
    if (typeof v === "string" && v) query.set(key, v);
  }
  const [{ data: list }, { data: techs }] = await Promise.all([
    serverGet<Card[]>(`/projects?${query}`),
    serverGet<Technology[]>("/technologies"),
  ]);

  return (
    <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col px-6 pb-16">
      <PublicHeader />
      <h1 className="text-3xl font-bold">المشاريع المفتوحة</h1>
      <p className="mt-2 text-muted">السعر وتقسيمه واضح من البداية، وأنت تختار تقدّم لو لا.</p>

      <form className="mt-6 flex flex-wrap gap-3 text-sm" action="/projects">
        <Select name="category" value={sp.category} label="النوع" options={CATEGORY} />
        <Select name="difficulty" value={sp.difficulty} label="الصعوبة" options={DIFFICULTY} />
        <Select name="mode" value={sp.mode} label="طريقة العمل" options={MODE} />
        <Select
          name="tech"
          value={sp.tech}
          label="التقنية"
          options={Object.fromEntries((techs ?? []).map((t) => [t.slug, t.name]))}
        />
        <button type="submit" className="rounded-lg bg-brand px-4 py-2 font-semibold text-bg">تصفية</button>
        {query.size > 0 && <Link href="/projects" className="px-2 py-2 text-muted hover:text-text">مسح</Link>}
      </form>

      {list && list.length > 0 ? (
        <div className="mt-8 grid gap-4 md:grid-cols-2">
          {list.map((p) => <ProjectCard key={p.id} p={p} href={`/projects/${p.id}`} />)}
        </div>
      ) : (
        <p className="glass mt-8 rounded-2xl p-8 text-center text-muted">ماكو مشاريع مفتوحة بهالفلتر حالياً.</p>
      )}
    </main>
  );
}

function Select({ name, value, label, options }: {
  name: string;
  value: string | string[] | undefined;
  label: string;
  options: Record<string, string>;
}) {
  return (
    <select
      name={name}
      defaultValue={typeof value === "string" ? value : ""}
      aria-label={label}
      className="rounded-lg border border-line bg-bg px-3 py-2"
    >
      <option value="">{label}: الكل</option>
      {Object.entries(options).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
    </select>
  );
}
