import Link from "next/link";
import { Logo } from "@/components/logo";
import { hasSession } from "@/lib/server-api";
import { t } from "@/lib/i18n";

export async function PublicHeader() {
  const loggedIn = await hasSession();
  return (
    <header className="flex flex-wrap items-center justify-between gap-4 py-6">
      <Link href="/"><Logo /></Link>
      <nav className="flex items-center gap-4 text-sm">
        <Link href="/projects" className="text-muted hover:text-text">{t.nav.projects}</Link>
        {loggedIn ? (
          <Link href="/dashboard" className="rounded-lg border border-line px-4 py-2 hover:border-brand hover:text-brand">
            {t.nav.dashboard}
          </Link>
        ) : (
          <>
            <Link href="/login" className="text-muted hover:text-text">{t.login}</Link>
            <Link href="/register" className="rounded-lg border border-line px-4 py-2 hover:border-brand hover:text-brand">
              {t.register}
            </Link>
          </>
        )}
      </nav>
    </header>
  );
}
