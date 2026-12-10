"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText, Field, Input } from "@/components/ui";
import { ApiError, money, type LedgerRow, type PayMethod, type Payout, type Wallet } from "@/lib/api";
import { t } from "@/lib/i18n";
import { formatDate, formatMoney, toMinor } from "@/lib/projects";
import { PAYOUT_STATUS, PAY_METHOD, WALLET_KIND } from "@/lib/talent";

const selectCls = "w-full rounded-lg border border-line bg-bg px-3 py-2.5";
const fetchAll = () => Promise.all([money.wallets(), money.payouts(), money.ledger()]);

export function WalletView() {
  const [wallets, setWallets] = useState<Wallet[] | null>(null);
  const [payouts, setPayouts] = useState<Payout[]>([]);
  const [rows, setRows] = useState<LedgerRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [asking, setAsking] = useState<Wallet | null>(null);

  const refresh = useCallback(() => fetchAll().then(([w, p, r]) => {
    setWallets(w);
    setPayouts(p);
    setRows(r);
  }), []);
  useEffect(() => {
    refresh();
  }, [refresh]);

  async function run(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      setAsking(null);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!asking) return;
    const f = new FormData(e.currentTarget);
    const amount = toMinor(String(f.get("amount")), asking.currency);
    if (amount == null) return setError("اكتب مبلغ صحيح.");
    run(() => money.requestPayout({
      currency: asking.currency,
      amount,
      method: String(f.get("method")) as PayMethod,
      destination: String(f.get("destination")),
      wallet: asking.kind,
    }));
  }

  if (!wallets) return <p className="text-muted">{t.loading}</p>;
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold">المحفظة</h1>
        <p className="mt-1 text-sm text-muted">
          كل عملة إلها رصيد منفصل وما يصير تحويل بينها. حصتك تنزل لما العميل يحرّر مبلغ المرحلة، ونصيبك من صندوق الجودة ينزل عند إغلاق المشروع.
        </p>
      </div>
      {error && <ErrorText>{error}</ErrorText>}
      {wallets.length === 0 && <Card><p className="text-muted">ما عندك رصيد بعد. أول مشروع مدفوع تشتغل عليه، حصتك تنزل هنا.</p></Card>}
      <div className="grid gap-4 md:grid-cols-2">
        {wallets.map((w) => (
          <Card key={`${w.kind}-${w.currency}`} className="flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <span className="text-sm text-muted">{WALLET_KIND[w.kind]} · {w.currency}</span>
              {w.reserved > 0 && <Badge tone="muted">محجوز للسحب {formatMoney(w.reserved, w.currency)}</Badge>}
            </div>
            <p className="text-3xl font-bold text-brand">{formatMoney(w.available, w.currency)}</p>
            <p className="text-xs text-muted">الرصيد الكلي {formatMoney(w.balance, w.currency)}</p>
            {w.available > 0 && asking?.kind !== w.kind && (
              <div><Button variant="ghost" onClick={() => setAsking(w)}>اطلب سحب</Button></div>
            )}
            {asking && asking.kind === w.kind && asking.currency === w.currency && (
              <form onSubmit={submit} className="mt-2 flex flex-col gap-3 border-t border-line pt-3">
                <Field label="المبلغ">
                  <Input name="amount" inputMode="decimal" required defaultValue={String(w.currency === "USD" ? w.available / 100 : w.available)} />
                </Field>
                <Field label="الطريقة">
                  <select name="method" className={selectCls}>
                    {Object.entries(PAY_METHOD).filter(([k]) => k !== "manual").map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </select>
                </Field>
                <Field label="رقم المحفظة أو الحساب" hint="ينحفظ مشفّر، والإدارة بس تشوفه وقت الصرف.">
                  <Input name="destination" required minLength={4} maxLength={200} autoComplete="off" />
                </Field>
                <div className="flex gap-2">
                  <Button type="submit">أرسل الطلب</Button>
                  <Button type="button" variant="ghost" onClick={() => setAsking(null)}>إلغاء</Button>
                </div>
              </form>
            )}
          </Card>
        ))}
      </div>

      {payouts.length > 0 && (
        <section className="flex flex-col gap-2">
          <h2 className="text-lg font-semibold">طلبات السحب</h2>
          {payouts.map((p) => (
            <Card key={p.id} className="flex flex-wrap items-center justify-between gap-2">
              <span>{formatMoney(p.amount, p.currency)} · {PAY_METHOD[p.method]} {p.destination_hint} · {formatDate(p.created_at)}</span>
              <span className="flex items-center gap-2">
                {p.reference && <span className="text-sm text-muted">وصل {p.reference}</span>}
                <Badge tone={p.status === "paid" ? "brand" : p.status === "rejected" ? "danger" : "muted"}>{PAYOUT_STATUS[p.status]}</Badge>
                {p.status === "requested" && <Button variant="ghost" className="px-3 py-1 text-sm" onClick={() => run(() => money.cancelPayout(p.id))}>إلغاء</Button>}
              </span>
            </Card>
          ))}
        </section>
      )}

      {rows.length > 0 && (
        <section className="flex flex-col gap-2">
          <h2 className="text-lg font-semibold">السجل</h2>
          <Card className="overflow-x-auto p-0">
            <table className="w-full text-sm">
              <thead className="text-muted">
                <tr className="border-b border-line">
                  <th className="p-3 text-start font-normal">التاريخ</th>
                  <th className="p-3 text-start font-normal">الحركة</th>
                  <th className="p-3 text-start font-normal">المشروع</th>
                  <th className="p-3 text-end font-normal">المبلغ</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={i} className="border-b border-line last:border-0">
                    <td className="p-3">{formatDate(r.created_at)}</td>
                    <td className="p-3">{r.kind_label}{r.memo && r.memo !== r.kind_label && <span className="text-muted"> · {r.memo}</span>}</td>
                    <td className="p-3 text-muted">{r.project_title ?? "—"}</td>
                    <td className={`p-3 text-end font-medium ${r.amount < 0 ? "text-danger" : "text-brand"}`} dir="ltr">
                      {r.amount > 0 ? "+" : "−"}{formatMoney(Math.abs(r.amount), r.currency)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </section>
      )}
    </div>
  );
}
