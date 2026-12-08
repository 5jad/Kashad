// Thin client for the Django Ninja API. Session cookie + CSRF header, JSON errors.

const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export type ApiErrorBody = { code: string; message: string; details: Record<string, unknown> };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

export type Me = {
  id: string;
  email: string;
  full_name: string;
  phone: string;
  preferred_language: "ar" | "en";
  roles: string[];
  email_verified: boolean;
  date_joined: string;
};

let csrfToken: string | null = null;

async function getCsrfToken(): Promise<string> {
  if (csrfToken) return csrfToken;
  const res = await fetch(`${API_URL}/api/v1/auth/csrf`, { credentials: "include" });
  csrfToken = ((await res.json()) as { csrf_token: string }).csrf_token;
  return csrfToken;
}

export async function api<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) headers["X-CSRFToken"] = await getCsrfToken();

  const res = await fetch(`${API_URL}/api/v1${path}`, {
    method,
    headers,
    credentials: "include",
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });

  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = (data ?? {}) as Partial<ApiErrorBody>;
    // Login rotates the CSRF token; drop the cached one so the next call fetches a fresh one.
    if (err.code === "csrf_failed") csrfToken = null;
    throw new ApiError(res.status, err.code ?? "http_error", err.message ?? res.statusText, err.details ?? {});
  }
  return data as T;
}

export const auth = {
  me: () => api<Me>("/me"),
  login: (email: string, password: string) =>
    api<Me>("/auth/login", { method: "POST", body: { email, password } }).finally(() => {
      csrfToken = null;
    }),
  register: (body: { email: string; password: string; full_name: string; role: "programmer" | "client" }) =>
    api<Me>("/auth/register", { method: "POST", body }).finally(() => {
      csrfToken = null;
    }),
  logout: () =>
    api<void>("/auth/logout", { method: "POST" }).finally(() => {
      csrfToken = null;
    }),
};
