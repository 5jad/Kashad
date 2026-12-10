"use client";

import { useState } from "react";
import { Turnstile, turnstileEnabled } from "@/components/turnstile";
import { Button, ErrorText, Field, Input } from "@/components/ui";
import { ApiError, accountEmails } from "@/lib/api";
import { t } from "@/lib/i18n";

export function ForgotForm() {
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [token, setToken] = useState<string | null>(null);

  if (sent)
    return (
      <p className="text-center leading-8 text-muted">
        إذا الإيميل مسجل عدنا، راح يوصلك رابط لتغيير كلمة المرور خلال دقائق. شيّك على البريد غير المرغوب هم.
      </p>
    );

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={async (e) => {
        e.preventDefault();
        const email = String(new FormData(e.currentTarget).get("email"));
        setPending(true);
        setError(null);
        try {
          await accountEmails.requestReset(email, token ?? undefined);
          setSent(true);
        } catch (err) {
          setError(err instanceof ApiError ? err.message : t.genericError);
        } finally {
          setPending(false);
        }
      }}
    >
      <Field label={t.email}>
        <Input name="email" type="email" dir="ltr" autoComplete="email" required />
      </Field>
      {turnstileEnabled && <Turnstile onToken={setToken} />}
      {error && <ErrorText>{error}</ErrorText>}
      <Button type="submit" disabled={pending}>{pending ? t.loading : "أرسل رابط"}</Button>
    </form>
  );
}
