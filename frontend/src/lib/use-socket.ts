"use client";

import { useEffect, useRef, useState } from "react";
import { wsUrl } from "@/lib/api";

/**
 * A JSON WebSocket to the API that reconnects with backoff.
 * Returns whether it is connected, so callers can fall back to polling.
 */
export function useSocket<T>(path: string | null, onMessage: (data: T) => void): boolean {
  const [open, setOpen] = useState(false);
  const handler = useRef(onMessage);
  useEffect(() => {
    handler.current = onMessage;
  }, [onMessage]);

  useEffect(() => {
    if (!path) return;
    let socket: WebSocket | null = null;
    let retry = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;

    const connect = () => {
      socket = new WebSocket(wsUrl(path));
      socket.onopen = () => {
        retry = 0;
        setOpen(true);
      };
      socket.onmessage = (e) => {
        try {
          handler.current(JSON.parse(e.data) as T);
        } catch {
          /* ignore malformed frames */
        }
      };
      socket.onclose = (e) => {
        setOpen(false);
        // 44xx = refused by the server (not logged in / not a member): don't hammer it.
        if (stopped || (e.code >= 4400 && e.code < 4500)) return;
        timer = setTimeout(connect, Math.min(30_000, 1000 * 2 ** retry++));
      };
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      socket?.close();
    };
  }, [path]);

  return open;
}
