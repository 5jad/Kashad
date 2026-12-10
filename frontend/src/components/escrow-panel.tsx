"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText, Field, Input } from "@/components/ui";
import { ApiError, money, type Escrow, type PayMethod } from "@/lib/api";
import { t } from "@/lib/i18n";
import { formatDate, formatMoney, toMinor } from "@/lib/projects";
import { DEPOSIT_STATUS, PAY_METHOD } from "@/lib/talent";

const selectCls = "w-full rounded-lg border border-line bg-bg px-3 py-2.5";

export function EscrowPanel({ projectId, status, onChange }: { projectId: string; status: string; onChange?: () => void }) {
  const [e, setE] = useState<Escrow | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => money.escrow(projectId).then(setE), [projectId]);
  useEffect(() => {
    money.escrow(projectId).then(setE).catch(() => setE(null));
  }, [projectId]);

  async function deposit(ev: React.FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    if (!e) return;
    const form = ev.currentTarget;
    const f = new FormData(form);
    setError(null);
    const amount = toMinor(String(f.get("amount")), e.currency);
    if (amount == null) return setError("اكتب مبلغ صحيح.");
    try {
      await money.deposit(projectId, {
        amount,
        method: String(f.get("method")) as PayMethod,
        reference: String(f.get("reference")),
        note: String(f.get("note")),
      });
      form.reset();
      await load();
      onChange?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  if (!e) return null;
  const pending = e.deposits.some((d) => d.status === "pending");
  const short = Math.max(e.price - e.held - e.released, 0);
  return (
    <Card className="flex flex-col gap-4">
      <h2 className="text-lg font-semibold">المبلغ المحجوز</h2>
      <div className="grid gap-3 sm:grid-cols-4">
        {[
          ["سعر المشروع", e.price],
          ["محجوز هسه", e.held],
          ["انصرف للفريق", e.released],
          ["مسترجع", e.refunded],
        ].map(([label, v]) => (
          <div key={label as string} className="rounded-lg border border-line p-3">
            <p className="text-xs text-muted">{label}</p>
            <p className="mt-1 font-semibold">{formatMoney(v as number, e.currency)}</p>
          </div>
        ))}
      </div>
      <p className="text-sm text-muted">
        فلوسكم تبقى محجوزة بالمنصة. كل مرحلة يعتمدها المشرف، تحرّرون مبلغها من صفحة التنفيذ، وينقسم: 70% للمبرمجين، 10% للمراجعة، 20% للمنصة.
      </p>

      {status === "awaiting_deposit" && (
        pending ? (
          <p className="rounded-lg border border-line p-3 text-sm">إيداعكم وصل، والإدارة تتأكد منه. أول ما يتأكد المبلغ كامل، ينتشر المشروع.</p>
        ) : (
          <form onSubmit={deposit} className="flex flex-col gap-3 rounded-lg border border-line p-4">
            <p className="text-sm">
              حوّلوا {formatMoney(short || e.price, e.currency)} بإحدى الطرق، وسجّلوا رقم الوصل هنا. الإدارة تتأكد وتحجز المبلغ.
            </p>
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label={`المبلغ (${e.currency === "USD" ? "دولار" : "دينار"})`}>
                <Input name="amount" inputMode="decimal" required defaultValue={String(e.currency === "USD" ? (short || e.price) / 100 : short || e.price)} />
              </Field>
              <Field label="طريقة التحويل">
                <select name="method" className={selectCls}>
                  {Object.entries(PAY_METHOD).filter(([k]) => k !== "manual").map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </Field>
              <Field label="رقم الوصل أو الحوالة"><Input name="reference" required minLength={3} maxLength={120} /></Field>
            </div>
            <Field label="ملاحظة (اختياري)"><Input name="note" maxLength={1000} /></Field>
            {error && <ErrorText>{error}</ErrorText>}
            <div><Button type="submit">سجّل الإيداع</Button></div>
          </form>
        )
      )}

      {e.deposits.length > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">الإيداعات</h3>
          {e.deposits.map((d) => (
            <div key={d.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
              <span>
                {formatMoney(d.confirmed_amount ?? d.declared_amount, d.currency)} · {PAY_METHOD[d.method]} · {d.reference} · {formatDate(d.created_at)}
              </span>
              <span className="flex items-center gap-2">
                {d.admin_note && <span className="text-muted">{d.admin_note}</span>}
                <Badge tone={d.status === "rejected" ? "danger" : d.status === "confirmed" ? "brand" : "muted"}>{DEPOSIT_STATUS[d.status]}</Badge>
              </span>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}
