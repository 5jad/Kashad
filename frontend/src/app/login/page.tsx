import type { Metadata } from "next";
import Link from "next/link";
import { LoginForm } from "./login-form";
import { Logo } from "@/components/logo";
import { Card } from "@/components/ui";
import { t } from "@/lib/i18n";

export const metadata: Metadata = { title: t.login };

export default function LoginPage() {
  return (
    <main className="flex flex-1 items-center justify-center px-6 py-16">
      <Card className="w-full max-w-md">
        <div className="mb-8 flex flex-col items-center gap-3">
          <Logo />
          <h1 className="text-2xl font-bold">{t.login}</h1>
        </div>
        <LoginForm />
        <p className="mt-4 text-center text-sm">
          <Link href="/forgot-password" className="text-muted hover:text-brand">نسيت كلمة المرور؟</Link>
        </p>
        <p className="mt-6 text-center text-sm text-muted">
          {t.noAccount} <Link href="/register" className="text-brand">{t.register}</Link>
        </p>
      </Card>
    </main>
  );
}
