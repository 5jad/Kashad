"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { notifications, type AppNotification } from "@/lib/api";
import { formatDateTime } from "@/lib/projects";
import { useSocket } from "@/lib/use-socket";

type State = { unread: number; items: AppNotification[] };

export function NotificationBell() {
  const router = useRouter();
  const [state, setState] = useState<State>({ unread: 0, items: [] });
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  const load = useCallback(() => notifications.list().then(setState).catch(() => undefined), []);

  const live = useSocket<{ type: string; notification: AppNotification }>("/ws/notifications/", (msg) => {
    if (msg.type !== "notification") return;
    setState((s) => ({ unread: s.unread + 1, items: [msg.notification, ...s.items].slice(0, 50) }));
  });

  useEffect(() => {
    void load();
    if (live) return;
    const id = setInterval(load, 60_000); // fallback while the socket is down
    return () => clearInterval(id);
  }, [load, live]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  async function openItem(n: AppNotification) {
    setOpen(false);
    if (!n.read) {
      setState((s) => ({
        unread: Math.max(0, s.unread - 1),
        items: s.items.map((i) => (i.id === n.id ? { ...i, read: true } : i)),
      }));
      await notifications.read([n.id]).catch(() => undefined);
    }
    if (n.url) router.push(n.url);
  }

  return (
    <div className="relative" ref={box}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-label={state.unread ? `التنبيهات: ${state.unread} جديدة` : "التنبيهات"}
        aria-expanded={open}
        className="relative rounded-lg px-3 py-2 text-muted hover:text-text"
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
          <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
          <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
        </svg>
        {state.unread > 0 && (
          <span className="absolute -top-0.5 end-0.5 min-w-4 rounded-full bg-brand px-1 text-center text-[10px] font-bold leading-4 text-bg">
            {state.unread > 99 ? "99+" : state.unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute end-0 z-20 mt-2 w-80 max-w-[90vw] rounded-xl border border-line bg-surface p-2 shadow-xl">
          <div className="flex items-center justify-between px-2 py-1">
            <span className="text-sm font-semibold">التنبيهات</span>
            {state.unread > 0 && (
              <button
                type="button"
                className="text-xs text-brand"
                onClick={async () => {
                  setState((s) => ({ unread: 0, items: s.items.map((i) => ({ ...i, read: true })) }));
                  await notifications.readAll().catch(() => undefined);
                }}
              >
                تعليم الكل كمقروء
              </button>
            )}
          </div>
          {state.items.length === 0 ? (
            <p className="px-2 py-6 text-center text-sm text-muted">ماكو تنبيهات.</p>
          ) : (
            <ul className="max-h-96 overflow-y-auto">
              {state.items.slice(0, 10).map((n) => (
                <li key={n.id}>
                  <button
                    type="button"
                    onClick={() => openItem(n)}
                    className={`w-full rounded-lg px-2 py-2 text-start text-sm hover:bg-bg ${n.read ? "text-muted" : "text-text"}`}
                  >
                    <span className="flex items-start gap-2">
                      {!n.read && <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-brand" aria-hidden />}
                      <span>
                        <span className="block">{n.title}</span>
                        <span className="block text-xs text-muted">{formatDateTime(n.created_at)}</span>
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <Link href="/notifications" onClick={() => setOpen(false)} className="block px-2 py-2 text-center text-xs text-brand">
            كل التنبيهات
          </Link>
        </div>
      )}
    </div>
  );
}
