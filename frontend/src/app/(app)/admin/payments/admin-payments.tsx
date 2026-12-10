"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText, Input } from "@/components/ui";
import { ApiError, money, type Deposit, type ExchangeRate, type PaymentsSummary, type Payout, type PricingRow } from "@/lib/api";
import { t } from "@/lib/i18n";
import { formatDate, formatMoney, fromMinor, toMinor } from "@/lib/projects";
import { PAYOUT_STATUS, PAY_METHOD } from "@/lib/talent";

const fetchAll = () =>
  Promise.all([money.admin.summary(), money.admin.deposits("pending"), money.admin.payouts(), money.admin.pricing(), money.admin.rates()]);

export function AdminPayments() {
  const [summary, setSummary] = useState<PaymentsSummary | null>(null);
  const [deposits, setDeposits] = useState<Deposit[]>([]);
  const [payouts, setPayouts] = useState<Payout[]>([]);
  const [pricing, setPricing] = useState<PricingRow[]>([]);
  const [rates, setRates] = useState<ExchangeRate[]>([]);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(() => fetchAll().then(([s, d, p, pr, r]) => {
    setSummary(s);
    setDeposits(d);
    setPayouts(p);
    setPricing(pr);
    setRates(r);
  }), []);
  useEffect(() => {
    refresh();
  }, [refresh]);

  async function run(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await refresh();
      return true;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
      return false;
    }
  }

  if (!summary) return <p className="text-muted">{t.loading}</p>;
  const live = payouts.filter((p) => p.status === "requested" || p.status === "approved");
  const done = payouts.filter((p) => !live.includes(p)).slice(0, 20);

  return (
    <div className="flex flex-col gap-8">
      <h1 className="text-2xl font-bold">المدفوعات</h1>
      {error && <ErrorText>{error}</ErrorText>}

      <section className="grid gap-4 md:grid-cols-2">
        {summary.totals.map((tt) => (
          <Card key={tt.currency} className="flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <h2 className="font-semibold">{tt.currency}</h2>
              <Badge tone={tt.balanced ? "brand" : "danger"}>{tt.balanced ? "الدفتر متوازن ✓" : "الدفتر غير متوازن!"}</Badge>
            </div>
            <dl className="grid grid-cols-2 gap-y-1 text-sm">
              <dt className="text-muted">إيرادات المنصة</dt><dd>{formatMoney(tt.platform_revenue, tt.currency)}</dd>
              <dt className="text-muted">محجوز للمشاريع</dt><dd>{formatMoney(tt.escrow, tt.currency)}</dd>
              <dt className="text-muted">صناديق الجودة</dt><dd>{formatMoney(tt.quality_pools, tt.currency)}</dd>
              <dt className="text-muted">بمحافظ الناس</dt><dd>{formatMoney(tt.wallets, tt.currency)}</dd>
            </dl>
          </Card>
        ))}
      </section>

      <Card className="flex flex-wrap items-center justify-between gap-3">
        <div data-testid="revenue-approx">
          <p className="text-sm text-muted">إيرادات المنصة الكلية تقريباً بالدينار</p>
          <p className="text-xl font-bold">
            {summary.revenue_iqd_approx != null ? formatMoney(summary.revenue_iqd_approx, "IQD") : "سجّل سعر صرف أول"}
          </p>
          <p className="text-xs text-muted">
            للتقارير بس؛ ماكو تحويل فعلي بين العملات.
            {summary.rate && ` سعر الصرف ${summary.rate.iqd_per_usd.toLocaleString("en-US")} د.ع للدولار (${summary.rate.effective_on}).`}
          </p>
        </div>
        {summary.queued_priority > 0 && <Badge tone="muted">مشاريع أولوية بالطابور: {summary.queued_priority}</Badge>}
      </Card>

      {summary.unsettled.length > 0 && (
        <section className="flex flex-col gap-2">
          <h2 className="text-lg font-semibold">مشاريع مغلقة بيها فلوس ما انوزعت</h2>
          {summary.unsettled.map((u) => (
            <Card key={u.project_id} className="flex flex-wrap items-center justify-between gap-2">
              <span>{u.title} · محجوز {formatMoney(u.escrow, u.currency)} · صندوق {formatMoney(u.pool, u.currency)}</span>
              <Button variant="ghost" onClick={() => run(() => money.admin.settle(u.project_id))}>أعد التسوية</Button>
            </Card>
          ))}
        </section>
      )}

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">إيداعات بانتظار التأكيد ({deposits.length})</h2>
        <p className="text-sm text-muted">تأكد من وصول المبلغ فعلاً بالحساب قبل التأكيد، واكتب المبلغ اللي وصل بالضبط.</p>
        {deposits.length === 0 && <p className="text-sm text-muted">ماكو.</p>}
        {deposits.map((d) => <DepositRow key={d.id} d={d} run={run} />)}
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">طلبات السحب ({live.length})</h2>
        {live.length === 0 && <p className="text-sm text-muted">ماكو طلبات مفتوحة.</p>}
        {live.map((p) => <PayoutRow key={p.id} p={p} run={run} />)}
        {done.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer text-muted">آخر الطلبات المنتهية</summary>
            <ul className="mt-2 flex flex-col gap-1">
              {done.map((p) => (
                <li key={p.id}>{p.user_name} · {formatMoney(p.amount, p.currency)} · {PAYOUT_STATUS[p.status]} {p.reference && `· ${p.reference}`}</li>
              ))}
            </ul>
          </details>
        )}
      </section>

      <Refund run={run} />
      <Pricing rows={pricing} run={run} />
      <Rates rows={rates} run={run} />
    </div>
  );
}

type Run = (fn: () => Promise<unknown>) => Promise<boolean>;

function DepositRow({ d, run }: { d: Deposit; run: Run }) {
  const [amount, setAmount] = useState(fromMinor(d.declared_amount, d.currency));
  const [note, setNote] = useState("");
  return (
    <Card className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{d.project_title}</h3>
        <span className="text-sm text-muted">من {d.submitted_by} · {formatDate(d.created_at)}</span>
      </div>
      <p className="text-sm">
        أعلن {formatMoney(d.declared_amount, d.currency)} عبر {PAY_METHOD[d.method]} · وصل <span dir="ltr">{d.reference}</span>
        {d.note && ` · ${d.note}`}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <Input aria-label="المبلغ اللي وصل" value={amount} onChange={(e) => setAmount(e.target.value)} className="w-40" />
        <Input placeholder="ملاحظة (إلزامية للرفض)" value={note} onChange={(e) => setNote(e.target.value)} />
        <Button onClick={() => {
          const minor = toMinor(amount, d.currency);
          if (minor != null) run(() => money.admin.confirm(d.id, minor, note));
        }}>
          تأكيد الوصول
        </Button>
        <Button variant="danger" onClick={() => run(() => money.admin.reject(d.id, note))}>رفض</Button>
      </div>
    </Card>
  );
}

function PayoutRow({ p, run }: { p: Payout; run: Run }) {
  const [dest, setDest] = useState<string | null>(null);
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  return (
    <Card className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{p.user_name}</h3>
        <span className="font-semibold text-brand">{formatMoney(p.amount, p.currency)}</span>
        <Badge tone="muted">{PAYOUT_STATUS[p.status]}</Badge>
        <span className="text-sm text-muted">{PAY_METHOD[p.method]} {p.destination_hint} · {formatDate(p.created_at)}</span>
      </div>
      {dest ? (
        <p className="text-sm">الوجهة: <span dir="ltr" className="font-mono">{dest}</span></p>
      ) : (
        <div>
          <Button variant="ghost" className="px-3 py-1 text-sm" onClick={() => run(async () => setDest((await money.admin.destination(p.id)).destination))}>
            اعرض الوجهة (تنسجل بالتدقيق)
          </Button>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {p.status === "approved" && (
          <Input placeholder="رقم وصل الصرف" value={reference} onChange={(e) => setReference(e.target.value)} className="w-48" />
        )}
        <Input placeholder="ملاحظة" value={note} onChange={(e) => setNote(e.target.value)} />
        {p.status === "requested" && <Button onClick={() => run(() => money.admin.decide(p.id, "approved", "", note))}>موافقة</Button>}
        {p.status === "approved" && <Button onClick={() => run(() => money.admin.decide(p.id, "paid", reference, note))}>انصرف</Button>}
        <Button variant="danger" onClick={() => run(() => money.admin.decide(p.id, "rejected", "", note))}>رفض</Button>
      </div>
    </Card>
  );
}

function Refund({ run }: { run: Run }) {
  const [projectId, setProjectId] = useState("");
  const [amount, setAmount] = useState("");
  const [currency, setCurrency] = useState("IQD");
  const [note, setNote] = useState("");
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-lg font-semibold">استرجاع للعميل</h2>
      <p className="text-sm text-muted">قبل بدء الشغل أو بعد إلغاء المشروع بس. المبلغ يطلع من المحجوز.</p>
      <div className="flex flex-wrap items-center gap-2">
        <Input placeholder="معرّف المشروع" value={projectId} onChange={(e) => setProjectId(e.target.value.trim())} className="w-80" />
        <Input placeholder="المبلغ" value={amount} onChange={(e) => setAmount(e.target.value)} className="w-32" />
        <select value={currency} onChange={(e) => setCurrency(e.target.value)} className="rounded-lg border border-line bg-bg px-3 py-2">
          <option value="IQD">IQD</option>
          <option value="USD">USD</option>
        </select>
        <Input placeholder="السبب" value={note} onChange={(e) => setNote(e.target.value)} />
        <Button variant="danger" onClick={() => {
          const minor = toMinor(amount, currency);
          if (minor != null) run(() => money.admin.refund(projectId, minor, note));
        }}>
          استرجع
        </Button>
      </div>
    </section>
  );
}

const PRICE_FIELDS = [
  ["min_price_beginner", "حد أدنى مبتدئ"],
  ["min_price_intermediate", "حد أدنى متوسط"],
  ["hiring_fee_base", "رسم التوظيف الأساسي"],
  ["priority_fee", "رسم الأولوية"],
] as const;

function Pricing({ rows, run }: { rows: PricingRow[]; run: Run }) {
  const [currency, setCurrency] = useState<"IQD" | "USD">("IQD");
  const [from, setFrom] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  function save() {
    const body = Object.fromEntries(PRICE_FIELDS.map(([k]) => [k, values[k] ? toMinor(values[k], currency) : null]));
    if (!body.min_price_beginner || !body.min_price_intermediate) return;
    run(async () => {
      await money.admin.addPricing({
        currency,
        ...(from ? { effective_from: new Date(from).toISOString() } : {}),
        min_price_beginner: body.min_price_beginner!,
        min_price_intermediate: body.min_price_intermediate!,
        hiring_fee_base: body.hiring_fee_base,
        priority_fee: body.priority_fee,
      });
      setValues({});
      setFrom("");
    });
  }
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-lg font-semibold">التسعير</h2>
      <p className="text-sm text-muted">ما نعدّل تسعيرة قديمة: نضيف وحدة جديدة تبدي من تاريخها، والقديمة تبقى بالسجل.</p>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-muted">
            <tr><th className="p-2 text-start">العملة</th><th className="p-2 text-start">تبدي من</th>{PRICE_FIELDS.map(([k, l]) => <th key={k} className="p-2 text-start">{l}</th>)}<th /></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} className="border-t border-line">
                <td className="p-2">{r.currency}</td>
                <td className="p-2">{formatDate(r.effective_from)}</td>
                {PRICE_FIELDS.map(([k]) => <td key={k} className="p-2">{r[k] != null ? formatMoney(r[k]!, r.currency) : "—"}</td>)}
                <td className="p-2">{r.current ? <Badge tone="brand">الحالية</Badge> : new Date(r.effective_from) > new Date() ? <Badge tone="muted">قادمة</Badge> : null}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-line p-3">
        <select value={currency} onChange={(e) => setCurrency(e.target.value as "IQD" | "USD")} className="rounded-lg border border-line bg-bg px-3 py-2">
          <option value="IQD">IQD</option>
          <option value="USD">USD</option>
        </select>
        {PRICE_FIELDS.map(([k, l]) => (
          <Input key={k} placeholder={l} value={values[k] ?? ""} onChange={(e) => setValues({ ...values, [k]: e.target.value })} className="w-40" dir="ltr" />
        ))}
        <Input type="datetime-local" value={from} onChange={(e) => setFrom(e.target.value)} className="w-56" aria-label="تبدي من" />
        <Button onClick={save}>أضف تسعيرة</Button>
      </div>
    </section>
  );
}

function Rates({ rows, run }: { rows: ExchangeRate[]; run: Run }) {
  const [day, setDay] = useState("");
  const [rate, setRate] = useState("");
  const [source, setSource] = useState("");
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-lg font-semibold">سعر الصرف (للتقارير)</h2>
      <div className="flex flex-wrap items-center gap-2">
        <Input type="date" value={day} onChange={(e) => setDay(e.target.value)} className="w-44" aria-label="اليوم" />
        <Input placeholder="دينار للدولار" value={rate} onChange={(e) => setRate(e.target.value)} className="w-36" dir="ltr" />
        <Input placeholder="المصدر" value={source} onChange={(e) => setSource(e.target.value)} />
        <Button onClick={() => {
          const n = Number(rate);
          if (day && Number.isInteger(n)) run(async () => { await money.admin.addRate({ effective_on: day, iqd_per_usd: n, source }); setRate(""); setSource(""); });
        }}>سجّل</Button>
      </div>
      {rows.length > 0 && (
        <ul className="flex flex-col gap-1 text-sm">
          {rows.slice(0, 10).map((r) => (
            <li key={r.id}>{r.effective_on} · {r.iqd_per_usd.toLocaleString("en-US")} د.ع{r.source && ` · ${r.source}`} · {r.created_by}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
