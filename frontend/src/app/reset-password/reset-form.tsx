"use client";

import Link from "next/link";
import { useState } from "react";
import { Button, ErrorText, Field, Input } from "@/components/ui";
import { ApiError, accountEmails } from "@/lib/api";
import { t } from "@/lib/i18n";

export function ResetForm({ uid, token }: { uid: string; token: string }) {
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(uid && token ? null : "الرابط ناقص. اطلب رابط جديد.");
  const [pending, setPending] = useState(false);

  if (done)
    return (
      <div className="text-center">
        <p className="leading-8">تغيّرت كلمة المرور ✓ وانطلعت من كل الأجهزة الثانية.</p>
        <Link href="/login" className="mt-4 inline-block text-brand underline">سجّل دخول</Link>
      </div>
    );

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={async (e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        const password = String(f.get("password"));
        if (password !== String(f.get("confirm"))) {
          setError("كلمتين المرور مو متطابقات.");
          return;
        }
        setPending(true);
        setError(null);
        try {
          await accountEmails.confirmReset(uid, token, password);
          setDone(true);
        } catch (err) {
          if (err instanceof ApiError) {
            const details = (err.details.password as string[] | undefined)?.join(" ");
            setError(details ? `${err.message} ${details}` : err.message);
          } else setError(t.genericError);
        } finally {
          setPending(false);
        }
      }}
    >
      <Field label="كلمة المرور الجديدة" hint="10 أحرف على الأقل.">
        <Input name="password" type="password" dir="ltr" autoComplete="new-password" minLength={10} required />
      </Field>
      <Field label="أعد كتابتها">
        <Input name="confirm" type="password" dir="ltr" autoComplete="new-password" minLength={10} required />
      </Field>
      {error && <ErrorText>{error}</ErrorText>}
      <Button type="submit" disabled={pending || !uid || !token}>{pending ? t.loading : "حفظ"}</Button>
      {error && <Link href="/forgot-password" className="text-center text-sm text-brand">اطلب رابط جديد</Link>}
    </form>
  );
}
