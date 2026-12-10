import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { PriceBreakdown } from "@/components/price-breakdown";
import { PublicHeader } from "@/components/public-header";
import { Badge, Card } from "@/components/ui";
import type { ProjectDetail } from "@/lib/api";
import { t } from "@/lib/i18n";
import { CATEGORY, DIFFICULTY, MODE, PROJECT_STATUS, formatMoney } from "@/lib/projects";
import { hasSession, serverGet } from "@/lib/server-api";
import { SeatApply } from "./seat-apply";

const UUID = /^[0-9a-f-]{36}$/i;

async function load(id: string) {
  if (!UUID.test(id)) return null;
  return (await serverGet<ProjectDetail>(`/projects/${id}`)).data;
}

export async function generateMetadata({ params }: PageProps<"/projects/[id]">): Promise<Metadata> {
  const p = await load((await params).id);
  return p ? { title: p.title, description: p.summary } : { title: "غير موجود" };
}

export default async function ProjectPage({ params }: PageProps<"/projects/[id]">) {
  const p = await load((await params).id);
  if (!p) notFound();
  const loggedIn = await hasSession();

  return (
    <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col px-6 pb-16">
      <PublicHeader />
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={p.category === "paid" ? "brand" : "muted"}>{CATEGORY[p.category]}</Badge>
        <Badge tone="muted">{MODE[p.mode]}</Badge>
        <Badge tone="muted">صعوبة: {DIFFICULTY[p.difficulty]}</Badge>
        <Badge tone="muted">المستوى: {t.levels[p.required_level]}</Badge>
        {p.status !== "open" && <Badge tone="muted">{PROJECT_STATUS[p.status] ?? p.status}</Badge>}
        {p.confidential && <Badge tone="danger">سري (NDA)</Badge>}
      </div>
      <h1 className="mt-4 text-3xl font-bold">{p.title}</h1>
      <p className="mt-2 text-muted">
        {p.organization_name ?? (p.origin === "platform" ? "كاشاد" : "جهة سرية")}
        {p.organization_verified && <span className="text-brand"> · موثّقة ✓</span>}
        {" · "}المدة المتوقعة {p.expected_duration_days} يوم
      </p>

      <div className="mt-8 grid gap-6 lg:grid-cols-[1fr_320px]">
        <div className="flex flex-col gap-6">
          <Card>
            <h2 className="font-semibold">عن المشروع</h2>
            <p className="mt-3 whitespace-pre-wrap leading-8">{p.description || p.summary}</p>
            {p.requirements && (
              <>
                <h3 className="mt-6 font-semibold">المتطلبات</h3>
                <p className="mt-3 whitespace-pre-wrap leading-8 text-muted">{p.requirements}</p>
              </>
            )}
            {!p.description && p.confidential && (
              <p className="mt-4 text-sm text-muted">التفاصيل الكاملة تظهر بعد تسجيل الدخول.</p>
            )}
          </Card>

          <section className="flex flex-col gap-4">
            <h2 className="text-xl font-semibold">المقاعد</h2>
            {p.seats.map((s) => (
              <Card key={s.id}>
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="font-semibold">{s.role_title}</h3>
                    {s.is_lead && <Badge>قائد الفريق</Badge>}
                    <Badge tone="muted">{t.levels[s.required_level]}</Badge>
                    <Badge tone="muted">{s.weight_percent}% من الشغل</Badge>
                  </div>
                  {s.amount != null && p.price && (
                    <span dir="ltr" className="font-display font-semibold text-brand">{formatMoney(s.amount, p.price.currency)}</span>
                  )}
                </div>
                {s.description && <p className="mt-3 whitespace-pre-wrap leading-7 text-muted">{s.description}</p>}
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {s.technologies.map((tech) => (
                    <span key={tech.slug} dir="ltr" className="rounded-md bg-surface px-2 py-0.5 text-xs text-muted">{tech.name}</span>
                  ))}
                </div>
                <div className="mt-4 border-t border-line pt-4">
                  {s.status !== "open" ? (
                    <p className="text-sm text-muted">المقعد انشغل.</p>
                  ) : s.blocked_reasons === null ? (
                    loggedIn ? (
                      <p className="text-sm text-muted">التقديم للمبرمجين فقط.</p>
                    ) : (
                      <Link href="/register?role=programmer" className="text-sm text-brand underline">
                        سجّل كمبرمج حتى تكدر تقدّم
                      </Link>
                    )
                  ) : (
                    <SeatApply seat={s} confidential={p.confidential} />
                  )}
                </div>
              </Card>
            ))}
          </section>
        </div>

        <aside className="flex flex-col gap-6">
          {p.price && (
            <Card>
              <h2 className="mb-4 font-semibold">السعر وتقسيمه</h2>
              <PriceBreakdown price={p.price} />
              <p className="mt-4 text-xs leading-6 text-muted">
                حصة المبرمجين تتقسم على المقاعد حسب وزن كل مقعد، وتنصرف على مراحل بعد موافقة المراجع.
              </p>
            </Card>
          )}
          {p.disclaimer_text && (
            <Card>
              <h2 className="font-semibold">ملاحظة</h2>
              <p className="mt-3 text-sm leading-7 text-muted">{p.disclaimer_text}</p>
            </Card>
          )}
        </aside>
      </div>
    </main>
  );
}
