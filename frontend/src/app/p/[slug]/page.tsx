import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Logo } from "@/components/logo";
import { Badge, Card } from "@/components/ui";
import type { PublicProfile } from "@/lib/api";
import { t } from "@/lib/i18n";

const API = `${(process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "")}/api/v1`;

async function getProfile(slug: string): Promise<PublicProfile | null> {
  if (!/^[a-z0-9-]{3,30}$/.test(slug)) return null;
  const res = await fetch(`${API}/programmers/${slug}`, { cache: "no-store" });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`profile fetch failed: ${res.status}`);
  return res.json();
}

export async function generateMetadata({ params }: PageProps<"/p/[slug]">): Promise<Metadata> {
  const p = await getProfile((await params).slug);
  if (!p) return { title: "غير موجود" };
  return { title: p.full_name, description: p.bio.slice(0, 160) };
}

export default async function PublicProfilePage({ params }: PageProps<"/p/[slug]">) {
  const p = await getProfile((await params).slug);
  if (!p) notFound();
  const levelName = t.levels[p.level as keyof typeof t.levels] ?? p.level;

  return (
    <main className="mx-auto flex min-h-dvh max-w-3xl flex-col gap-6 px-5 py-10">
      <Link href="/" className="self-start"><Logo /></Link>
      <Card>
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-bold">{p.full_name}</h1>
          <Badge>{levelName}</Badge>
        </div>
        <p className="mt-2 text-sm text-muted">
          {[p.university, p.graduation_year && `دفعة ${p.graduation_year}`].filter(Boolean).join(" · ")}
        </p>
        {p.bio && <p className="mt-5 whitespace-pre-wrap leading-8">{p.bio}</p>}
        {p.github_username && (
          <a href={`https://github.com/${p.github_username}`} target="_blank" rel="noopener noreferrer nofollow" dir="ltr" className="mt-4 inline-block text-brand underline">
            github.com/{p.github_username}
          </a>
        )}
      </Card>

      {p.verified_skills.length > 0 && (
        <Card>
          <h2 className="font-semibold">مهارات موثّقة من كاشاد</h2>
          <ul className="mt-4 flex flex-wrap gap-2">
            {p.verified_skills.map((s) => (
              <li key={s.technology + s.source}>
                <Badge>{s.name}{s.score != null && ` · ${Math.round(s.score * 100)}%`}</Badge>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {p.declared_skills.length > 0 && (
        <Card>
          <h2 className="font-semibold">مهارات يذكرها المبرمج</h2>
          <ul className="mt-4 flex flex-wrap gap-2">
            {p.declared_skills.map((s) => <li key={s.technology}><Badge tone="muted">{s.name}</Badge></li>)}
          </ul>
        </Card>
      )}
    </main>
  );
}
