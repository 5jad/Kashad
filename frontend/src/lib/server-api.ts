import "server-only";
import { cookies } from "next/headers";

const API = `${(process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "")}/api/v1`;
const SESSION_COOKIE = "sessionid";

/** GET from the API on the server, forwarding only the session cookie so answers fit the visitor. */
export async function serverGet<T>(path: string): Promise<{ status: number; data: T | null }> {
  const session = (await cookies()).get(SESSION_COOKIE);
  const res = await fetch(`${API}${path}`, {
    cache: "no-store",
    headers: session ? { cookie: `${SESSION_COOKIE}=${session.value}` } : {},
  });
  if (res.status === 404 || res.status === 422) return { status: res.status, data: null };
  if (!res.ok) throw new Error(`API ${path} failed: ${res.status}`);
  return { status: res.status, data: (await res.json()) as T };
}

export async function hasSession(): Promise<boolean> {
  return (await cookies()).has(SESSION_COOKIE);
}
