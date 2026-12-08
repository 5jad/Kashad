"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Turnstile, turnstileEnabled } from "@/components/turnstile";
import { Button, Field, Input } from "@/components/ui";
import { ApiError, auth } from "@/lib/api";
import { t } from "@/lib/i18n";

export function LoginForm() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [resetKey, setResetKey] = useState(0);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setPending(true);
    setError(null);
    try {
      await auth.login(String(form.get("email")), String(form.get("password")), token ?? undefined);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    } finally {
      setPending(false);
      setResetKey((k) => k + 1);
    }
  }

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-4">
      <Field label={t.email}>
        <Input name="email" type="email" dir="ltr" autoComplete="email" required />
      </Field>
      <Field label={t.password}>
        <Input name="password" type="password" dir="ltr" autoComplete="current-password" required />
      </Field>
      <Turnstile onToken={setToken} resetKey={resetKey} />
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      <Button type="submit" disabled={pending || (turnstileEnabled && !token)}>{pending ? t.loading : t.login}</Button>
    </form>
  );
}
