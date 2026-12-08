"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Logo } from "@/components/logo";
import { Button, Card } from "@/components/ui";
import { ApiError, auth, type Me } from "@/lib/api";
import { t } from "@/lib/i18n";

export function DashboardView() {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);

  useEffect(() => {
    auth
      .me()
      .then(setMe)
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) router.replace("/login");
      });
  }, [router]);

  if (!me) return <p className="text-muted">{t.loading}</p>;

  return (
    <div className="flex flex-col gap-8">
      <header className="flex items-center justify-between">
        <Logo />
        <Button
          variant="ghost"
          onClick={async () => {
            await auth.logout();
            router.replace("/login");
          }}
        >
          {t.logout}
        </Button>
      </header>
      <Card>
        <h1 className="text-2xl font-bold">
          {t.welcome}، {me.full_name}
        </h1>
        <p className="mt-4 text-sm text-muted">{t.yourRoles}</p>
        <ul className="mt-2 flex flex-wrap gap-2">
          {me.roles.map((r) => (
            <li key={r} className="rounded-full border border-brand/40 px-3 py-1 text-sm text-brand">
              {t.roles[r] ?? r}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
