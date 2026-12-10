import type { Metadata } from "next";
import Link from "next/link";
import { Logo } from "@/components/logo";
import { Card } from "@/components/ui";
import { ForgotForm } from "./forgot-form";

export const metadata: Metadata = { title: "نسيت كلمة المرور" };

export default function ForgotPasswordPage() {
  return (
    <main className="flex flex-1 items-center justify-center px-6 py-16">
      <Card className="w-full max-w-md">
        <div className="mb-8 flex flex-col items-center gap-3">
          <Logo />
          <h1 className="text-2xl font-bold">نسيت كلمة المرور</h1>
        </div>
        <ForgotForm />
        <p className="mt-6 text-center text-sm text-muted">
          <Link href="/login" className="text-brand">رجوع لتسجيل الدخول</Link>
        </p>
      </Card>
    </main>
  );
}
