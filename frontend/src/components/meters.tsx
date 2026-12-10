/** Small, accessible figures for dashboards: stat tiles, meters and ranked bars (one hue). */

export function StatTile({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <p className="text-sm text-muted">{label}</p>
      <p className="mt-1 text-2xl font-semibold">{value}</p>
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </div>
  );
}

/** One ratio against its whole. The track is a lighter step of the fill's hue. */
export function Meter({ label, value, note }: { label: string; value: number | null; note?: string }) {
  const pct = value == null ? 0 : Math.round(Math.max(0, Math.min(1, value)) * 100);
  return (
    <div className="text-sm" title={`${label}: ${value == null ? "ماكو بيانات بعد" : `${pct}%`}`}>
      <div className="flex justify-between gap-3">
        <span>{label}</span>
        <span className="font-semibold" dir="ltr">{value == null ? "—" : `${pct}%`}</span>
      </div>
      <div
        className="mt-1.5 h-2 rounded-full bg-brand/15"
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={value == null ? undefined : pct}
      >
        {value != null && pct > 0 && <div className="h-2 rounded-full bg-brand" style={{ width: `${pct}%` }} />}
      </div>
      {note && <p className="mt-1 text-xs text-muted">{note}</p>}
    </div>
  );
}

/** Horizontal bars sharing one baseline and one scale. Rows keep the order given. */
export function BarList({ rows, label }: { rows: { name: string; value: number }[]; label: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  if (rows.length === 0) return <p className="text-sm text-muted">ماكو بيانات بعد.</p>;
  return (
    <ul className="flex flex-col gap-2 text-sm" aria-label={label}>
      {rows.map((r) => (
        <li key={r.name} className="grid grid-cols-[8rem_1fr_3rem] items-center gap-3" title={`${r.name}: ${r.value}`}>
          <span className="truncate">{r.name}</span>
          <span className="h-3 rounded-e-[4px] bg-transparent">
            {r.value > 0 && (
              <span className="block h-3 rounded-e-[4px] bg-brand" style={{ width: `${(r.value / max) * 100}%` }} />
            )}
          </span>
          <span className="text-end font-semibold tabular-nums">{r.value}</span>
        </li>
      ))}
    </ul>
  );
}
