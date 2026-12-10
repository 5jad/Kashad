import type { Metadata } from "next";
import { headers } from "next/headers";
import Link from "next/link";
import QRCode from "qrcode";
import { Logo } from "@/components/logo";
import type { VerifiedCertificate } from "@/lib/api";
import { CATEGORY, DIFFICULTY } from "@/lib/projects";
import { serverGet } from "@/lib/server-api";
import { PrintButton } from "./print-button";

const CODE = /^KSH-[A-Z0-9]{4}-[A-Z0-9]{4}$/i;

async function getCertificate(code: string) {
  if (!CODE.test(code)) return null;
  return (await serverGet<VerifiedCertificate>(`/verify/${code.toUpperCase()}`)).data;
}

export async function generateMetadata({ params }: PageProps<"/verify/[code]">): Promise<Metadata> {
  const c = await getCertificate((await params).code);
  if (!c) return { title: "شهادة غير موجودة", robots: { index: false } };
  return { title: `شهادة ${c.programmer_name} — ${c.public_title}`, robots: { index: false } };
}

const fmt = (iso: string) => new Date(iso).toLocaleDateString("ar-IQ", { dateStyle: "long" });

export default async function VerifyPage({ params }: PageProps<"/verify/[code]">) {
  const code = (await params).code;
  const c = await getCertificate(code);

  if (!c) {
    return (
      <main className="mx-auto flex min-h-dvh max-w-xl flex-col items-center justify-center gap-4 px-5 text-center">
        <Link href="/"><Logo /></Link>
        <h1 className="text-xl font-bold">ماكو شهادة بهالرمز</h1>
        <p className="text-muted" dir="ltr">{code}</p>
        <p className="text-sm text-muted">تأكد من الرمز المكتوب على الشهادة. أي شهادة ما تطلع هنا مو صادرة من كاشاد.</p>
      </main>
    );
  }

  const h = await headers();
  const origin = `${h.get("x-forwarded-proto") ?? "https"}://${h.get("host")}`;
  const url = `${origin}/verify/${c.verification_code}`;
  const qr = await QRCode.toString(url, { type: "svg", margin: 0, width: 112, errorCorrectionLevel: "M" });

  return (
    <main className="certificate-page mx-auto flex min-h-dvh max-w-4xl flex-col gap-4 px-4 py-8">
      <div className="no-print flex flex-wrap items-center justify-between gap-3">
        <Link href="/"><Logo /></Link>
        <div className="flex items-center gap-3">
          {c.profile_slug && <Link className="text-sm text-brand underline" href={`/p/${c.profile_slug}`}>بروفايل المبرمج</Link>}
          {!c.revoked && <PrintButton />}
        </div>
      </div>

      <div
        role="status"
        className={`no-print rounded-lg border px-4 py-3 text-sm ${c.revoked ? "border-danger text-danger" : "border-brand/50 text-brand"}`}
      >
        {c.revoked
          ? `هذي الشهادة ملغاة.${c.revoked_reason ? ` السبب: ${c.revoked_reason}` : ""}`
          : "✓ شهادة صحيحة صادرة من كاشاد."}
      </div>

      <article className="certificate relative overflow-hidden rounded-2xl border-4 border-double border-brand bg-white p-10 text-center text-neutral-900 shadow-sm">
        {c.revoked && (
          <span className="pointer-events-none absolute inset-0 flex items-center justify-center text-7xl font-black text-red-600/20 -rotate-12">
            ملغاة
          </span>
        )}
        <p className="text-sm tracking-widest text-neutral-500">KASHAD · كاشاد</p>
        <h1 className="mt-4 text-3xl font-bold">شهادة إنجاز مشروع</h1>
        <p className="mt-8 text-neutral-600">تشهد منصة كاشاد بأن</p>
        <p className="mt-3 text-4xl font-black">{c.programmer_name}</p>
        <p className="mt-6 leading-8 text-neutral-700">
          أنجز{c.kind === "partial" ? " جزءاً من" : ""} مشروع <strong>«{c.public_title}»</strong> بدور{" "}
          <strong>{c.role_title}</strong>
          <br />
          تحت إشراف ومراجعة {c.reviewer_name ? <strong>{c.reviewer_name}</strong> : "مشرف كاشاد"}، وانسلّم بتاريخ{" "}
          {fmt(c.completed_on)}.
        </p>

        <dl className="mx-auto mt-8 grid max-w-2xl grid-cols-2 gap-4 text-sm md:grid-cols-4">
          <Item label="نوع المشروع" value={CATEGORY[c.category] ?? c.category} />
          <Item label="المستوى" value={DIFFICULTY[c.difficulty] ?? c.difficulty} />
          <Item label="تقييم المشرف" value={c.reviewer_rating ? `${c.reviewer_rating} / 5` : "—"} />
          <Item label="النقاط" value={String(c.points)} />
        </dl>
        {c.technologies.length > 0 && (
          <p className="mt-6 text-sm text-neutral-600" dir="ltr">{c.technologies.join(" · ")}</p>
        )}

        <div className="mt-10 flex items-end justify-between gap-6 text-start text-xs text-neutral-500">
          <div>
            <p>رمز التحقق</p>
            <p className="mt-1 font-mono text-base text-neutral-900" dir="ltr">{c.verification_code}</p>
            <p className="mt-1" dir="ltr">{url}</p>
            <p className="mt-1">تاريخ الإصدار: {fmt(c.issued_at)}</p>
          </div>
          {/* QR is generated on the server from our own URL; no user input reaches the SVG. */}
          <div className="h-28 w-28 shrink-0" aria-label="رمز QR للتحقق" dangerouslySetInnerHTML={{ __html: qr }} />
        </div>
      </article>
    </main>
  );
}

function Item({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-neutral-200 p-3">
      <dt className="text-neutral-500">{label}</dt>
      <dd className="mt-1 font-semibold">{value}</dd>
    </div>
  );
}
