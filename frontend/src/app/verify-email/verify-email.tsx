"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ApiError, accountEmails } from "@/lib/api";

const verifyOnce = (token: string) =>
  accountEmails
    .verify(token)
    .then(() => "ok" as const)
    .catch((err) => (err instanceof ApiError ? err.message : "صار خطأ، حاول مرة ثانية."));

export function VerifyEmail({ token }: { token: string }) {
  const [result, setResult] = useState<"pending" | "ok" | string>(token ? "pending" : "الرابط ناقص.");

  useEffect(() => {
    if (token) verifyOnce(token).then(setResult);
  }, [token]);

  if (result === "pending") return <p className="text-muted">جاري التأكيد…</p>;
  if (result === "ok")
    return (
      <>
        <h1 className="text-xl font-bold">تأكد إيميلك ✓</h1>
        <Link href="/dashboard" className="mt-4 inline-block text-brand underline">روح للوحة</Link>
      </>
    );
  return (
    <>
      <h1 className="text-xl font-bold">ما تأكد الإيميل</h1>
      <p className="mt-3 text-sm text-muted">{result}</p>
      <p className="mt-2 text-sm text-muted">سجّل دخول واطلب رابط جديد من الشريط اللي فوك.</p>
      <Link href="/login" className="mt-4 inline-block text-brand underline">تسجيل الدخول</Link>
    </>
  );
}
