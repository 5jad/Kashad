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
  login: (email: string, password: string, turnstile_token?: string) =>
    api<Me>("/auth/login", { method: "POST", body: { email, password, turnstile_token } }).finally(() => {
      csrfToken = null;
    }),
  register: (body: {
    email: string;
    password: string;
    full_name: string;
    role: "programmer" | "client";
    turnstile_token?: string;
  }) =>
    api<Me>("/auth/register", { method: "POST", body }).finally(() => {
      csrfToken = null;
    }),
  logout: () =>
    api<void>("/auth/logout", { method: "POST" }).finally(() => {
      csrfToken = null;
    }),
};

// --- Sprint 1 types and calls ----------------------------------------------

export type Technology = { slug: string; name: string; category: string };
export type Skill = { technology: string; name: string; source: string; score: number | null };

export type MyProfile = {
  public_slug: string;
  is_public: boolean;
  bio: string;
  university: string;
  graduation_year: number | null;
  github_username: string;
  level: string;
  status: string;
  total_points: number;
  git_assessment_passed: boolean;
  skills: Skill[];
  completeness: number;
};

export type PublicProfile = {
  public_slug: string;
  full_name: string;
  bio: string;
  university: string;
  graduation_year: number | null;
  github_username: string;
  level: string;
  verified_skills: Skill[];
  declared_skills: Skill[];
  member_since: string;
};

export type Organization = {
  id: string;
  kind: "individual" | "company";
  name: string;
  website: string;
  sector: string;
  description: string;
  city: string;
  verified: boolean;
  my_role: "owner" | "member" | null;
};

export type Member = { user_id: string; full_name: string; email: string; role: string };

export type AssessmentKind = "entry" | "git";
export type Attempt = {
  id: string;
  kind: AssessmentKind;
  status: "in_progress" | "submitted" | "graded" | "expired";
  started_at: string;
  deadline_at: string;
  submitted_at: string | null;
  answer_text: string;
  repo_url: string;
  task: { title: string; instructions: string; time_limit_minutes: number; technologies: string[] } | null;
  score: number | null;
  passed: boolean | null;
  feedback: string;
};
export type AssessmentState = {
  kind: AssessmentKind;
  passed: boolean;
  can_start: boolean;
  reason: string | null;
  retry_at: string | null;
  current: Attempt | null;
  history: Attempt[];
};

export type ReviewAttempt = {
  id: string;
  kind: AssessmentKind;
  status: string;
  programmer_name: string;
  programmer_slug: string;
  task_title: string;
  task_technologies: string[];
  grading_notes: string;
  started_at: string;
  submitted_at: string | null;
  answer_text: string;
  repo_url: string;
  score: number | null;
  passed: boolean | null;
  feedback: string;
};

export const catalog = {
  technologies: () => api<Technology[]>("/technologies"),
};

export const profile = {
  get: () => api<MyProfile>("/me/programmer-profile"),
  update: (body: Partial<Omit<MyProfile, "skills" | "completeness">>) =>
    api<MyProfile>("/me/programmer-profile", { method: "PATCH", body }),
  setSkills: (technologies: string[]) => api<MyProfile>("/me/skills", { method: "PUT", body: { technologies } }),
};

export const orgs = {
  mine: () => api<Organization[]>("/me/organizations"),
  get: (id: string) => api<Organization>(`/organizations/${id}`),
  create: (body: Partial<Organization>) => api<Organization>("/organizations", { method: "POST", body }),
  update: (id: string, body: Partial<Organization>) =>
    api<Organization>(`/organizations/${id}`, { method: "PATCH", body }),
  members: (id: string) => api<Member[]>(`/organizations/${id}/members`),
  addMember: (id: string, email: string) =>
    api<Member>(`/organizations/${id}/members`, { method: "POST", body: { email } }),
  removeMember: (id: string, userId: string) =>
    api<void>(`/organizations/${id}/members/${userId}`, { method: "DELETE" }),
};

export const assessments = {
  state: (kind: AssessmentKind) => api<AssessmentState>(`/me/assessments/${kind}`),
  start: (kind: AssessmentKind) => api<Attempt>("/me/assessments", { method: "POST", body: { kind } }),
  submit: (id: string, answer_text: string, repo_url: string) =>
    api<Attempt>(`/me/assessments/${id}/submit`, {
      method: "POST",
      body: { answer_text, repo_url: repo_url || null },
    }),
  reviewQueue: (status: "submitted" | "graded" = "submitted") =>
    api<ReviewAttempt[]>(`/review/assessments?status=${status}`),
  grade: (id: string, body: { score: number; feedback: string; skills: { technology: string; score: number }[] }) =>
    api<ReviewAttempt>(`/review/assessments/${id}/grade`, { method: "POST", body }),
};
