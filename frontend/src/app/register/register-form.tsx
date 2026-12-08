"use client";

import { useRouter } from "next/navigation";
import { use, useState } from "react";
import { Turnstile, turnstileEnabled } from "@/components/turnstile";
import { Button, Field, Input } from "@/components/ui";
import { ApiError, auth } from "@/lib/api";
import { t } from "@/lib/i18n";

type Role = "programmer" | "client";

export function RegisterForm({ initialRolePromise }: { initialRolePromise: Promise<Role> }) {
  const router = useRouter();
  const [role, setRole] = useState<Role>(use(initialRolePromise));
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [pending, setPending] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [resetKey, setResetKey] = useState(0);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setPending(true);
    setError(null);
    setFieldErrors({});
    try {
      await auth.register({
        email: String(form.get("email")),
        password: String(form.get("password")),
        full_name: String(form.get("full_name")),
        role,
        turnstile_token: token ?? undefined,
      });
      router.push("/dashboard");
    } catch (err) {
      if (err instanceof ApiError) {
        const pw = err.details.password as string[] | undefined;
        if (pw?.length) setFieldErrors({ password: pw.join(" ") });
        else setError(err.message);
      } else {
        setError(t.genericError);
      }
    } finally {
      setPending(false);
      setResetKey((k) => k + 1);
    }
  }

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-4">
      <fieldset className="grid grid-cols-2 gap-2">
        <legend className="mb-1.5 text-sm text-muted">{t.iAm}</legend>
        {(["programmer", "client"] as const).map((r) => (
          <button
            key={r}
            type="button"
            aria-pressed={role === r}
            onClick={() => setRole(r)}
            className={`rounded-lg border px-3 py-2.5 text-sm transition ${
              role === r ? "border-brand text-brand" : "border-line text-muted hover:text-text"
            }`}
          >
            {r === "programmer" ? t.roleProgrammer : t.roleClient}
          </button>
        ))}
      </fieldset>
      <Field label={t.fullName}>
        <Input name="full_name" autoComplete="name" required minLength={2} />
      </Field>
      <Field label={t.email}>
        <Input name="email" type="email" dir="ltr" autoComplete="email" required />
      </Field>
      <Field label={t.password} hint={t.passwordHint} error={fieldErrors.password}>
        <Input name="password" type="password" dir="ltr" autoComplete="new-password" required minLength={10} />
      </Field>
      <Turnstile onToken={setToken} resetKey={resetKey} />
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      <Button type="submit" disabled={pending || (turnstileEnabled && !token)}>{pending ? t.loading : t.register}</Button>
    </form>
  );
}
