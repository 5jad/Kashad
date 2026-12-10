"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Card } from "@/components/ui";
import { disputes, type Dispute } from "@/lib/api";
import { t } from "@/lib/i18n";
import { DISPUTE_OUTCOME, DISPUTE_STATUS, formatDate } from "@/lib/projects";

export function DisputeList() {
  const [items, setItems] = useState<Dispute[] | null>(null);
  useEffect(() => {
    disputes.list().then(setItems).catch(() => setItems([]));
  }, []);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold">النزاعات</h1>
        <p className="mt-1 text-sm leading-7 text-muted">
          أي خلاف ينحل عن طريق المشرف كطرف ثالث، وحكمه نهائي. إذا الخلاف على المشرف نفسه، تحكم الإدارة.
        </p>
      </div>
      <Card>
        {items === null ? (
          <p className="text-muted">{t.loading}</p>
        ) : items.length === 0 ? (
          <p className="text-sm text-muted">ماكو نزاعات. تكدر تفتح نزاع من مساحة عمل المشروع إذا صار خلاف.</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {items.map((d) => (
              <li key={d.id}>
                <Link href={`/disputes/${d.id}`} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line px-4 py-3 hover:border-brand/50">
                  <span>
                    <span className="font-semibold">{d.project_title}</span>
                    <span className="block text-xs text-muted">
                      {d.reason_label} · فتحه {d.opened_by_name} · {formatDate(d.created_at)} · الحَكَم: {d.arbiter_name}
                    </span>
                  </span>
                  <Badge tone={d.status === "resolved" ? "muted" : "danger"}>
                    {d.status === "resolved" ? DISPUTE_OUTCOME[d.outcome] : DISPUTE_STATUS[d.status]}
                  </Badge>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
