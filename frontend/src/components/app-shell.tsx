"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, use, useCallback, useEffect, useState, type ReactNode } from "react";
import { Logo } from "@/components/logo";
import { NotificationBell } from "@/components/notification-bell";
import { VerifyEmailBanner } from "@/components/verify-email-banner";
import { ApiError, auth, type Me } from "@/lib/api";
import { t } from "@/lib/i18n";

type MeContextValue = { me: Me; refresh: () => Promise<void> };
const MeContext = createContext<MeContextValue | null>(null);

export function useMe(): MeContextValue {
  const ctx = use(MeContext);
  if (!ctx) throw new Error("useMe must be used inside <AppShell>");
  return ctx;
}

const NAV: { href: string; label: string; roles: string[] }[] = [
  { href: "/dashboard", label: t.nav.dashboard, roles: [] },
  { href: "/me/profile", label: t.nav.profile, roles: ["programmer"] },
  { href: "/assessment/entry", label: t.nav.assessment, roles: ["programmer"] },
  { href: "/projects", label: t.nav.projects, roles: [] },
  { href: "/me/applications", label: t.nav.myApplications, roles: ["programmer"] },
  { href: "/me/progress", label: "نقاطي وشهاداتي", roles: ["programmer"] },
  { href: "/tracks", label: "المسارات", roles: ["programmer"] },
  { href: "/me/requests", label: "طلبات الشركات", roles: ["programmer"] },
  { href: "/me/wallet", label: "المحفظة", roles: ["programmer", "reviewer"] },
  { href: "/client/projects", label: t.nav.clientProjects, roles: ["client"] },
  { href: "/org", label: t.nav.organizations, roles: ["client"] },
  { href: "/org/talent", label: "المواهب والتوظيف", roles: ["client"] },
  { href: "/review/assessments", label: t.nav.review, roles: ["reviewer", "admin"] },
  { href: "/review/queue", label: t.nav.reviewQueue, roles: ["reviewer", "admin"] },
  { href: "/review/projects", label: t.nav.reviewProjects, roles: ["reviewer", "admin"] },
  { href: "/disputes", label: "النزاعات", roles: [] },
  { href: "/review/stats", label: "درجة جودتي", roles: ["reviewer"] },
  { href: "/admin/projects", label: t.nav.adminProjects, roles: ["admin"] },
  { href: "/admin/audits", label: "التدقيق", roles: ["admin"] },
  { href: "/admin/metrics", label: "المقاييس", roles: ["admin"] },
  { href: "/admin/talent", label: "المسارات والتوظيف", roles: ["admin"] },
  { href: "/admin/payments", label: "المدفوعات", roles: ["admin"] },
];

export function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);

  const refresh = useCallback(async () => {
    try {
      setMe(await auth.me());
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) router.replace("/login");
    }
  }, [router]);

  useEffect(() => {
    // Load the signed-in user once when the shell mounts.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh]);

  if (!me) return <p className="p-10 text-muted">{t.loading}</p>;

  const links = NAV.filter((n) => n.roles.length === 0 || n.roles.some((r) => me.roles.includes(r)));
  // Highlight only the most specific match, so /org/talent does not also light up /org.
  const active = links
    .filter((n) => pathname === n.href || pathname.startsWith(`${n.href}/`))
    .reduce<string | null>((best, n) => (best && best.length >= n.href.length ? best : n.href), null);
  return (
    <MeContext value={{ me, refresh }}>
      <div className="mx-auto flex w-full max-w-5xl flex-1 flex-col px-6">
        <header className="flex flex-wrap items-center justify-between gap-4 py-6">
          <Link href="/dashboard"><Logo /></Link>
          <nav className="flex flex-wrap items-center gap-1 text-sm">
            {links.map((n) => (
              <Link
                key={n.href}
                href={n.href}
                className={`rounded-lg px-3 py-2 transition ${
                  n.href === active ? "bg-surface text-brand" : "text-muted hover:text-text"
                }`}
              >
                {n.label}
              </Link>
            ))}
            <NotificationBell />
            <button
              onClick={async () => {
                await auth.logout();
                router.replace("/login");
              }}
              className="rounded-lg px-3 py-2 text-muted hover:text-danger"
            >
              {t.logout}
            </button>
          </nav>
        </header>
        {!me.email_verified && <VerifyEmailBanner email={me.email} />}
        <main className="flex-1 pb-16">{children}</main>
      </div>
    </MeContext>
  );
}
