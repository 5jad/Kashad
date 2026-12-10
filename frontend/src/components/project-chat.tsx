"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Card, ErrorText } from "@/components/ui";
import { ApiError, chat, type ChatMessage, type ChatRoom } from "@/lib/api";
import { t } from "@/lib/i18n";
import { formatDateTime } from "@/lib/projects";
import { useSocket } from "@/lib/use-socket";

const ROOM_LABEL: Record<ChatRoom, string> = { team: "الفريق والمشرف", client: "ويا العميل" };
const CLOSED = new Set(["closed", "cancelled"]);

export function ProjectChat({ projectId, status, myId }: { projectId: string; status: string; myId: string }) {
  const [rooms, setRooms] = useState<ChatRoom[]>([]);
  const [room, setRoom] = useState<ChatRoom | null>(null);

  useEffect(() => {
    chat
      .rooms(projectId)
      .then((r) => {
        setRooms(r.rooms);
        setRoom(r.rooms[0] ?? null);
      })
      .catch(() => setRooms([]));
  }, [projectId]);

  if (!room) return null;
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold">المحادثة</h2>
        {rooms.length > 1 && (
          <div role="tablist" className="flex gap-1 text-sm">
            {rooms.map((r) => (
              <button
                key={r}
                role="tab"
                aria-selected={r === room}
                onClick={() => setRoom(r)}
                className={`rounded-lg px-3 py-1.5 ${r === room ? "bg-bg text-brand" : "text-muted hover:text-text"}`}
              >
                {ROOM_LABEL[r]}
              </button>
            ))}
          </div>
        )}
      </div>
      <Room key={room} projectId={projectId} room={room} myId={myId} closed={CLOSED.has(status)} />
    </Card>
  );
}

function Room({ projectId, room, myId, closed }: { projectId: string; room: ChatRoom; myId: string; closed: boolean }) {
  const [messages, setMessages] = useState<ChatMessage[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const list = useRef<HTMLUListElement>(null);

  const add = useCallback((m: ChatMessage) => {
    setMessages((xs) => (xs && !xs.some((x) => x.id === m.id) ? [...xs, m] : xs));
  }, []);
  const load = useCallback(() => chat.history(projectId, room).then(setMessages).catch(() => undefined), [projectId, room]);

  const live = useSocket<{ type: string; message: ChatMessage }>(`/ws/projects/${projectId}/chat/${room}/`, (msg) => {
    if (msg.type === "message") add(msg.message);
  });

  useEffect(() => {
    void load();
    if (live) return;
    const id = setInterval(load, 15_000); // fallback while the socket is down
    return () => clearInterval(id);
  }, [load, live]);

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [messages]);

  return (
    <div className="mt-4 flex flex-col gap-3">
      <ul ref={list} className="flex max-h-96 min-h-32 flex-col gap-2 overflow-y-auto rounded-lg bg-bg p-3" aria-live="polite">
        {messages === null && <li className="text-sm text-muted">{t.loading}</li>}
        {messages?.length === 0 && <li className="text-sm text-muted">ماكو رسائل بعد. ابدأ المحادثة.</li>}
        {messages?.map((m) => {
          const mine = m.author_id === myId;
          return (
            <li key={m.id} className={`max-w-[85%] rounded-xl px-3 py-2 text-sm ${mine ? "self-start bg-brand/15" : "self-end bg-surface"}`}>
              {!mine && <p className="text-xs font-semibold text-brand">{m.author_name}</p>}
              <p className="whitespace-pre-wrap break-words leading-7">{m.body}</p>
              <p className="mt-0.5 text-[11px] text-muted">{formatDateTime(m.created_at)}</p>
            </li>
          );
        })}
      </ul>
      {closed ? (
        <p className="text-sm text-muted">المحادثة مقفولة لأن المشروع انتهى.</p>
      ) : (
        <form
          className="flex items-end gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const body = String(new FormData(form).get("body") ?? "").trim();
            if (!body) return;
            setSending(true);
            setError(null);
            try {
              add(await chat.send(projectId, room, body));
              form.reset();
            } catch (err) {
              setError(err instanceof ApiError ? err.message : t.genericError);
            } finally {
              setSending(false);
            }
          }}
        >
          <textarea
            name="body"
            rows={2}
            maxLength={4000}
            required
            placeholder="اكتب رسالة…"
            aria-label="رسالة"
            className="flex-1 rounded-lg border border-line bg-bg px-3 py-2 text-sm outline-none focus:border-brand"
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                e.currentTarget.form?.requestSubmit();
              }
            }}
          />
          <Button type="submit" disabled={sending}>إرسال</Button>
        </form>
      )}
      {error && <ErrorText>{error}</ErrorText>}
    </div>
  );
}
