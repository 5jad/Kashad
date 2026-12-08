import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { RegisterForm } from "./register-form";
import { Logo } from "@/components/logo";
import { Card } from "@/components/ui";
import { t } from "@/lib/i18n";

export const metadata: Metadata = { title: t.register };

export default function RegisterPage({ searchParams }: PageProps<"/register">) {
  return (
    <main className="flex flex-1 items-center justify-center px-6 py-16">
      <Card className="w-full max-w-md">
        <div className="mb-8 flex flex-col items-center gap-3">
          <Logo />
          <h1 className="text-2xl font-bold">{t.register}</h1>
        </div>
        {/* searchParams is request data: it streams in behind a Suspense boundary (Cache Components). */}
        <Suspense fallback={<p className="text-center text-muted">{t.loading}</p>}>
          <RegisterForm
            initialRolePromise={searchParams.then((p) => (p.role === "client" ? "client" : "programmer"))}
          />
        </Suspense>
        <p className="mt-6 text-center text-sm text-muted">
          {t.haveAccount} <Link href="/login" className="text-brand">{t.login}</Link>
        </p>
      </Card>
    </main>
  );
}
