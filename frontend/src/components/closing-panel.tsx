"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText, Field, Textarea } from "@/components/ui";
import { ApiError, progress, type Closing, type RatingBody } from "@/lib/api";
import { t } from "@/lib/i18n";
import { formatDate } from "@/lib/projects";

const CLOSING_STATUSES = new Set(["delivered", "rated", "warranty", "closed"]);

/** After delivery: client acceptance and rating, warranty countdown, certificate, programmer rates client. */
export function ClosingPanel({ projectId, status }: { projectId: string; status: string }) {
  const [c, setC] = useState<Closing | null>(null);
  const visible = CLOSING_STATUSES.has(status);

  useEffect(() => {
    if (visible) progress.closing(projectId).then(setC).catch(() => setC(null));
  }, [projectId, visible, status]);

  if (!visible || !c) return null;
  return (
    <Card>
      <h2 className="font-semibold">استلام المشروع وإغلاقه</h2>
      <ol className="mt-4 grid gap-2 text-sm md:grid-cols-3">
        <Step done label="التسليم" when={c.delivered_at} />
        <Step done={c.status !== "delivered"} label="استلام العميل" when={null} />
        <Step done={c.status === "closed"} label="انتهاء الضمان والإغلاق" when={c.closed_at} />
      </ol>

      {c.status === "delivered" && c.accept_deadline && (
        <p className="mt-4 text-sm leading-7 text-muted">
          {c.can_accept ? "راجع الشغل واستلمه." : "بانتظار استلام العميل."} إذا ما رد العميل لغاية{" "}
          {formatDate(c.accept_deadline)} يُعتبر مستلَم تلقائياً.
        </p>
      )}
      {c.status === "warranty" && c.warranty_ends_at && (
        <p className="mt-4 text-sm leading-7 text-muted">
          فترة الضمان لغاية {formatDate(c.warranty_ends_at)}: الفريق يصلّح أي خلل يطلع. بعدها ينغلق المشروع
          {c.my_role === "programmer" ? " وتطلع شهادتك ونقاطك." : "."}
        </p>
      )}
      {c.status === "closed" && c.ownership_transferred_at && (
        <p className="mt-4 text-sm text-brand">انتقلت ملكية الريبو للعميل بتاريخ {formatDate(c.ownership_transferred_at)}.</p>
      )}
      {c.client_rating != null && c.my_role !== "client" && (
        <p className="mt-2 text-sm">تقييم العميل للجودة: <Stars n={c.client_rating} /></p>
      )}

      {c.can_accept && (
        <RatingForm
          title="استلام المشروع وتقييم الفريق"
          submit="استلام المشروع"
          onSubmit={(body) => progress.accept(projectId, body)}
          onDone={setC}
        />
      )}
      {c.can_rate_client && (
        <RatingForm
          title="قيّم تجربتك ويا العميل"
          submit="إرسال التقييم"
          onSubmit={(body) => progress.rateClient(projectId, body)}
          onDone={setC}
        />
      )}

      {c.my_certificate && (
        <div className="mt-5 flex flex-wrap items-center gap-3 rounded-lg border border-brand/40 p-4">
          <Badge>شهادة</Badge>
          <span className="text-sm">{c.my_certificate.points} نقطة</span>
          <Link className="text-sm text-brand underline" href={`/verify/${c.my_certificate.verification_code}`}>
            عرض الشهادة وطباعتها
          </Link>
        </div>
      )}
    </Card>
  );
}

function Step({ done, label, when }: { done: boolean; label: string; when: string | null }) {
  return (
    <li className={`rounded-lg border p-3 ${done ? "border-brand/50 text-text" : "border-line text-muted"}`}>
      {done ? "✓ " : "○ "}
      {label}
      {when && <span className="block text-xs text-muted">{formatDate(when)}</span>}
    </li>
  );
}

export function Stars({ n }: { n: number }) {
  return (
    <span aria-label={`${n} من 5`} className="text-brand">
      {"★".repeat(n)}
      <span className="text-muted">{"★".repeat(5 - n)}</span>
    </span>
  );
}

function StarInput({ name, label }: { name: string; label: string }) {
  const [v, setV] = useState(5);
  return (
    <fieldset className="flex items-center gap-3 text-sm">
      <legend className="sr-only">{label}</legend>
      <span className="w-20 text-muted">{label}</span>
      <input type="hidden" name={name} value={v} />
      {[1, 2, 3, 4, 5].map((i) => (
        <button
          key={i}
          type="button"
          aria-label={`${label}: ${i}`}
          aria-pressed={v === i}
          onClick={() => setV(i)}
          className={`text-2xl leading-none ${i <= v ? "text-brand" : "text-muted/40"}`}
        >
          ★
        </button>
      ))}
    </fieldset>
  );
}

function RatingForm({ title, submit, onSubmit, onDone }: {
  title: string;
  submit: string;
  onSubmit: (body: RatingBody) => Promise<Closing>;
  onDone: (c: Closing) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="mt-5 flex flex-col gap-3 rounded-lg border border-line p-4"
      onSubmit={async (e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        setBusy(true);
        setError(null);
        try {
          onDone(await onSubmit({
            quality: Number(f.get("quality")),
            timeliness: Number(f.get("timeliness")),
            comment: String(f.get("comment") ?? ""),
          }));
        } catch (err) {
          setError(err instanceof ApiError ? err.message : t.genericError);
        } finally {
          setBusy(false);
        }
      }}
    >
      <h3 className="font-semibold">{title}</h3>
      <StarInput name="quality" label="الجودة" />
      <StarInput name="timeliness" label="الالتزام" />
      <Field label="ملاحظة (اختياري)">
        <Textarea name="comment" rows={3} maxLength={2000} />
      </Field>
      {error && <ErrorText>{error}</ErrorText>}
      <Button type="submit" disabled={busy}>{busy ? t.loading : submit}</Button>
    </form>
  );
}
