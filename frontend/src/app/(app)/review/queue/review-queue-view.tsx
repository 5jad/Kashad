"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Card } from "@/components/ui";
import { work, type QueueItem } from "@/lib/api";
import { t } from "@/lib/i18n";
import { formatDateTime } from "@/lib/projects";

export function ReviewQueueView() {
  const [items, setItems] = useState<QueueItem[] | null>(null);
  useEffect(() => {
    work.queue().then(setItems);
  }, []);

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold">طابور المراجعة</h1>
      <p className="text-sm text-muted">الأقدم أولاً. المبرمج ينتظر ردك حتى يكمل.</p>
      {!items ? (
        <p className="text-muted">{t.loading}</p>
      ) : items.length === 0 ? (
        <Card><p className="text-muted">ماكو شي ينتظر مراجعتك حالياً.</p></Card>
      ) : (
        <ul className="flex flex-col gap-3">
          {items.map((i) => (
            <li key={i.id}>
              <Link
                href={i.kind === "task" ? `/tasks/${i.id}` : `/work/${i.project_id}`}
                className="glass flex flex-wrap items-center justify-between gap-3 rounded-xl px-5 py-4 hover:border-brand"
              >
                <span className="flex flex-wrap items-center gap-2">
                  <Badge tone={i.kind === "task" ? "muted" : "brand"}>{i.kind === "task" ? `تاسك #${i.number}` : `مرحلة ${i.number}`}</Badge>
                  <span className="font-semibold">{i.title}</span>
                  <span className="text-sm text-muted">· {i.project_title}</span>
                  {i.round > 1 && <Badge tone="danger">الجولة {i.round}</Badge>}
                </span>
                <span className="text-xs text-muted">{formatDateTime(i.waiting_since)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
