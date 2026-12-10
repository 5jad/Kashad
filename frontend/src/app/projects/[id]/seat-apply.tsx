"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, ErrorText, Textarea } from "@/components/ui";
import { ApiError, projects, type Seat } from "@/lib/api";
import { t } from "@/lib/i18n";
import { APPLICATION_STATUS, BLOCK_REASON } from "@/lib/projects";

export function SeatApply({ seat, confidential }: { seat: Seat; confidential: boolean }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  if (seat.my_application && seat.my_application !== "withdrawn" && seat.my_application !== "rejected") {
    return (
      <p className="text-sm">
        تقديمك: <span className="text-brand">{APPLICATION_STATUS[seat.my_application]}</span>{" "}
        <Link href="/me/applications" className="text-muted underline">تقديماتي</Link>
      </p>
    );
  }
  const reasons = (seat.blocked_reasons ?? []).filter((r) => r !== "already_applied" || !seat.my_application);
  if (reasons.length > 0) {
    return (
      <ul className="flex flex-col gap-1 text-sm text-muted">
        {reasons.map((r) => <li key={r}>• {BLOCK_REASON[r] ?? r}</li>)}
      </ul>
    );
  }
  if (!open) return <Button onClick={() => setOpen(true)}>قدّم على هالمقعد</Button>;

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setPending(true);
    setError(null);
    try {
      await projects.apply(seat.id, {
        motivation: String(f.get("motivation") ?? ""),
        accept_nda: f.get("accept_nda") === "on",
      });
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    } finally {
      setPending(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3">
      <Textarea name="motivation" rows={3} maxLength={2000} placeholder="ليش هالمقعد يناسبك؟ (اختياري)" />
      {confidential && (
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" name="accept_nda" required className="mt-1 accent-[var(--brand)]" />
          أوافق على اتفاقية عدم الإفصاح: ما أشارك تفاصيل أو كود المشروع خارج المنصة.
        </label>
      )}
      <div className="flex items-center gap-3">
        <Button type="submit" disabled={pending}>{pending ? t.loading : "تأكيد التقديم"}</Button>
        <Button type="button" variant="ghost" onClick={() => setOpen(false)}>{t.cancel}</Button>
        <ErrorText>{error}</ErrorText>
      </div>
    </form>
  );
}
