import type { Price } from "@/lib/api";
import { formatMoney, priceRows } from "@/lib/projects";

export function PriceBreakdown({ price, compact = false }: { price: Price; compact?: boolean }) {
  if (compact) {
    return (
      <span className="text-sm">
        <span className="font-semibold text-brand">{formatMoney(price.total, price.currency)}</span>
        <span className="text-muted"> · للمبرمجين {formatMoney(price.programmers, price.currency)}</span>
      </span>
    );
  }
  return (
    <dl className="grid gap-2 text-sm">
      <div className="flex justify-between border-b border-line pb-2">
        <dt className="font-semibold">السعر الكلي</dt>
        <dd dir="ltr" className="font-display font-semibold text-brand">{formatMoney(price.total, price.currency)}</dd>
      </div>
      {priceRows(price).map((r) => (
        <div key={r.label} className="flex justify-between">
          <dt className={r.strong ? "" : "text-muted"}>{r.label}</dt>
          <dd dir="ltr" className={r.strong ? "font-semibold" : "text-muted"}>{formatMoney(r.value, price.currency)}</dd>
        </div>
      ))}
    </dl>
  );
}
