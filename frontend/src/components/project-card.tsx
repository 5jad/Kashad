import Link from "next/link";
import { PriceBreakdown } from "@/components/price-breakdown";
import { Badge } from "@/components/ui";
import type { ProjectCard as Card } from "@/lib/api";
import { CATEGORY, DIFFICULTY, MODE, PROJECT_STATUS, formatDate } from "@/lib/projects";

export function ProjectCard({ p, href, showStatus = false }: { p: Card; href: string; showStatus?: boolean }) {
  return (
    <Link href={href} className="glass flex flex-col gap-3 rounded-2xl p-5 transition hover:border-brand">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={p.category === "paid" ? "brand" : "muted"}>{CATEGORY[p.category]}</Badge>
        <Badge tone="muted">{MODE[p.mode]}</Badge>
        <Badge tone="muted">{DIFFICULTY[p.difficulty]}</Badge>
        {p.priority_until && <Badge tone="brand">⚡ أولوية للأنسب لحد {formatDate(p.priority_until)}</Badge>}
        {showStatus && <Badge tone={p.status === "changes_requested" || p.status === "rejected" ? "danger" : "muted"}>{PROJECT_STATUS[p.status] ?? p.status}</Badge>}
      </div>
      <h2 className="text-lg font-semibold">{p.title}</h2>
      <p className="text-sm leading-7 text-muted">{p.summary}</p>
      <div className="flex flex-wrap gap-1.5">
        {p.technologies.map((t) => (
          <span key={t.slug} dir="ltr" className="rounded-md bg-surface px-2 py-0.5 text-xs text-muted">{t.name}</span>
        ))}
      </div>
      <div className="mt-auto flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-xs text-muted">
        <span>
          {p.organization_name ?? (p.origin === "platform" ? "كاشاد" : "جهة سرية")}
          {p.organization_verified && <span className="text-brand"> ✓</span>}
          {" · "}{p.expected_duration_days} يوم
          {p.seats_total > 0 && ` · ${p.seats_open}/${p.seats_total} مقاعد متاحة`}
        </span>
        {p.price && <PriceBreakdown price={p.price} compact />}
      </div>
    </Link>
  );
}
