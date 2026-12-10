"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Button, Card } from "@/components/ui";
import { notifications, type AppNotification } from "@/lib/api";
import { t } from "@/lib/i18n";
import { formatDateTime } from "@/lib/projects";

export function NotificationsList() {
  const [items, setItems] = useState<AppNotification[] | null>(null);

  useEffect(() => {
    notifications
      .list()
      .then((r) => setItems(r.items))
      .catch(() => setItems([]));
  }, []);

  if (!items) return <p className="text-muted">{t.loading}</p>;
  const unread = items.filter((n) => !n.read).length;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">التنبيهات</h1>
        {unread > 0 && (
          <Button
            variant="ghost"
            onClick={async () => {
              await notifications.readAll();
              setItems((xs) => xs?.map((n) => ({ ...n, read: true })) ?? null);
            }}
          >
            تعليم الكل كمقروء
          </Button>
        )}
      </div>
      <Card>
        {items.length === 0 ? (
          <p className="text-sm text-muted">ماكو تنبيهات بعد. أول ما يصير شي يخصك، يطلع هنا.</p>
        ) : (
          <ul className="flex flex-col divide-y divide-line">
            {items.map((n) => (
              <li key={n.id} className="flex items-start gap-3 py-3">
                <span className={`mt-2 h-2 w-2 shrink-0 rounded-full ${n.read ? "bg-transparent" : "bg-brand"}`} aria-hidden />
                <div className="flex-1">
                  {n.url ? (
                    <Link
                      href={n.url}
                      className="font-semibold hover:text-brand"
                      onClick={() => !n.read && notifications.read([n.id]).catch(() => undefined)}
                    >
                      {n.title}
                    </Link>
                  ) : (
                    <p className="font-semibold">{n.title}</p>
                  )}
                  {n.body && <p className="mt-1 text-sm text-muted">{n.body}</p>}
                  <p className="mt-1 text-xs text-muted">{formatDateTime(n.created_at)}</p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
