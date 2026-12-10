import Link from "next/link";
import { Logo } from "@/components/logo";
import { t } from "@/lib/i18n";

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col px-6">
      <header className="flex items-center justify-between py-6">
        <Logo />
        <nav className="flex items-center gap-4 text-sm">
          <Link href="/projects" className="text-muted hover:text-text">{t.nav.projects}</Link>
          <Link href="/login" className="text-muted hover:text-text">{t.login}</Link>
          <Link href="/register" className="rounded-lg border border-line px-4 py-2 hover:border-brand hover:text-brand">
            {t.register}
          </Link>
        </nav>
      </header>

      <section className="flex flex-1 flex-col items-start justify-center gap-6 py-24">
        <p dir="ltr" className="font-display text-sm tracking-[0.3em] text-brand">REACH. ACHIEVE. IMPACT.</p>
        <h1 className="text-4xl font-bold leading-tight md:text-6xl">{t.heroTitle}</h1>
        <p className="max-w-2xl text-lg leading-8 text-muted">{t.heroBody}</p>
        <div className="flex flex-wrap gap-3 pt-2">
          <Link href="/register?role=programmer" className="rounded-lg bg-brand px-6 py-3 font-semibold text-bg hover:brightness-110">
            {t.ctaProgrammer}
          </Link>
          <Link href="/register?role=client" className="rounded-lg border border-line px-6 py-3 font-semibold hover:border-brand hover:text-brand">
            {t.ctaClient}
          </Link>
        </div>
      </section>
    </main>
  );
}
