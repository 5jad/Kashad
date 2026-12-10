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
  total_points: number;
  completed_projects: CompletedProject[];
};

export type CompletedProject = {
  verification_code: string;
  public_title: string;
  role_title: string;
  category: string;
  difficulty: string;
  technologies: string[];
  reviewer_rating: number | null;
  points: number;
  completed_on: string;
};

export type Organization = {
  id: string;
  kind: "individual" | "company";
  name: string;
  website: string;
  sector: string;
  description: string;
  city: string;
  github_account: string;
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

// ---------- projects (sprint 2) ----------

export type Tech = { slug: string; name: string };
export type Price = {
  currency: "IQD" | "USD";
  total: number;
  programmers: number;
  reviewer: number;
  platform: number;
  quality_pool: number;
};
export type Seat = {
  id: string;
  role_title: string;
  is_lead: boolean;
  required_level: string;
  weight_percent: number;
  amount: number | null;
  description: string;
  status: string;
  technologies: Tech[];
  my_application: string | null;
  blocked_reasons: string[] | null;
};
export type ProjectCard = {
  id: string;
  title: string;
  summary: string;
  category: "training" | "free" | "paid";
  origin: string;
  mode: "solo" | "team";
  difficulty: "beginner" | "intermediate";
  required_level: string;
  expected_duration_days: number;
  status: string;
  technologies: Tech[];
  price: Price | null;
  organization_name: string | null;
  organization_verified: boolean;
  seats_total: number;
  seats_open: number;
  published_at: string | null;
  priority_until?: string | null;
};
export type ProjectDetail = ProjectCard & {
  description: string;
  requirements: string;
  disclaimer_text: string;
  confidential: boolean;
  seats: Seat[];
  can_manage: boolean;
  can_review: boolean;
  organization_id: string | null;
  review_notes: { decision: string; note: string; created_at: string }[];
  reviewer_name: string | null;
};
export type ProjectInput = {
  organization_id?: string | null;
  category: "training" | "free" | "paid";
  title: string;
  summary: string;
  description: string;
  requirements: string;
  technologies: string[];
  difficulty: string;
  required_level: string;
  mode: string;
  expected_duration_days: number;
  price_amount: number | null;
  currency: "IQD" | "USD" | null;
  confidential: boolean;
};
export type SeatInput = {
  role_title: string;
  weight_percent: number;
  is_lead: boolean;
  required_level: string;
  technologies: string[];
  description: string;
};
export type MyApplication = {
  id: string;
  status: string;
  project_id: string;
  project_title: string;
  project_status: string;
  seat_id: string;
  seat_title: string;
  motivation: string;
  created_at: string;
  decided_at: string | null;
};
export type Applicant = {
  id: string;
  status: string;
  seat_id: string;
  programmer_name: string;
  programmer_slug: string;
  programmer_level: string;
  completed_projects: number;
  motivation: string;
  ranking_score: number | null;
  ranking_breakdown: Record<string, number>;
  blocked_reasons: string[];
  created_at: string;
};
export type MyAssignment = {
  id: string;
  project_id: string;
  project_title: string;
  project_status: string;
  seat_title: string;
  role: string;
  status: string;
  joined_at: string;
};
export type Reviewer = { id: string; full_name: string; email: string };

export const projects = {
  get: (id: string) => api<ProjectDetail>(`/projects/${id}`),
  mine: () => api<ProjectCard[]>("/client/projects"),
  create: (body: ProjectInput) => api<ProjectDetail>("/projects", { method: "POST", body }),
  update: (id: string, body: Partial<ProjectInput>) => api<ProjectDetail>(`/projects/${id}`, { method: "PATCH", body }),
  remove: (id: string) => api<void>(`/projects/${id}`, { method: "DELETE" }),
  submit: (id: string) => api<ProjectDetail>(`/projects/${id}/submit`, { method: "POST" }),
  apply: (seatId: string, body: { motivation: string; accept_nda: boolean }) =>
    api<MyApplication>(`/seats/${seatId}/applications`, { method: "POST", body }),
  withdraw: (appId: string) => api<MyApplication>(`/applications/${appId}`, { method: "DELETE" }),
  myApplications: () => api<MyApplication[]>("/me/applications"),
  myAssignments: () => api<MyAssignment[]>("/me/assignments"),
  reviewList: () => api<ProjectCard[]>("/review/projects"),
  applicants: (id: string) => api<Applicant[]>(`/review/projects/${id}/applications`),
  select: (appId: string) => api<MyApplication>(`/review/applications/${appId}/select`, { method: "POST" }),
  reject: (appId: string, note: string) =>
    api<MyApplication>(`/review/applications/${appId}/reject`, { method: "POST", body: { note } }),
  adminQueue: (status = "pending_review") => api<ProjectCard[]>(`/admin/projects?status=${status}`),
  setSeats: (id: string, seats: SeatInput[]) =>
    api<ProjectDetail>(`/admin/projects/${id}/seats`, { method: "PUT", body: seats }),
  decide: (id: string, body: { decision: string; note: string; reviewer_id?: string | null }) =>
    api<ProjectDetail>(`/admin/projects/${id}/decision`, { method: "POST", body }),
  reviewers: () => api<Reviewer[]>("/admin/reviewers"),
};

// ---------- execution (sprint 3) ----------

export type Person = { id: string; full_name: string; github_username: string };
export type WorkTask = {
  id: string;
  number: number;
  milestone_id: string;
  title: string;
  description: string;
  status: "todo" | "in_progress" | "in_review" | "done";
  priority: "high" | "medium" | "low";
  weight: number;
  due_date: string | null;
  github_branch: string;
  pr_url: string;
  review_round: number;
  assignees: Person[];
  suggested_branch: string;
};
export type WorkMilestone = {
  id: string;
  order: number;
  title: string;
  description: string;
  due_date: string;
  amount: number | null;
  status: "pending" | "in_progress" | "in_review" | "approved" | "released";
  tasks: WorkTask[];
};
export type Workspace = {
  id: string;
  title: string;
  status: string;
  category: string;
  currency: string;
  my_role: "programmer" | "reviewer" | "admin" | "client";
  mode: "solo" | "team";
  is_lead: boolean;
  can_plan: boolean;
  my_programmer_id: string | null;
  github_repo: string;
  github_enabled: boolean;
  reviewer_name: string | null;
  team: Person[];
  milestones: WorkMilestone[];
  can_deliver: boolean;
  delivered_at: string | null;
};
export type TaskDetail = WorkTask & {
  project_id: string;
  project_title: string;
  my_role: Workspace["my_role"];
  is_mine: boolean;
  comments: { id: string; author_name: string; body: string; created_at: string }[];
  reviews: { decision: string; round: number; comments: string; rating: number | null; reviewer_name: string; created_at: string }[];
};
export type Activity = {
  kind: string;
  action: string;
  actor_github: string;
  title: string;
  url: string;
  sha: string;
  pr_number: number | null;
  branch: string;
  task_number: number | null;
  occurred_at: string;
};
export type QueueItem = {
  kind: "task" | "milestone";
  id: string;
  project_id: string;
  project_title: string;
  title: string;
  number: number | null;
  round: number;
  pr_url: string;
  waiting_since: string;
};
type ReviewBody = { decision: "approved" | "changes_requested"; comments: string; rating?: number | null };

export const work = {
  workspace: (id: string) => api<Workspace>(`/projects/${id}/workspace`),
  activity: (id: string) => api<Activity[]>(`/projects/${id}/activity`),
  addMilestone: (id: string, body: { title: string; description: string; due_date: string; amount?: number | null }) =>
    api<WorkMilestone>(`/projects/${id}/milestones`, { method: "POST", body }),
  addTask: (id: string, body: { milestone_id: string; title: string; description: string; priority: string; weight?: number; due_date: string | null; assignee_ids?: string[] }) =>
    api<WorkTask>(`/projects/${id}/tasks`, { method: "POST", body }),
  task: (id: string) => api<TaskDetail>(`/tasks/${id}`),
  updateTask: (id: string, body: Partial<Pick<WorkTask, "github_branch" | "title" | "description" | "priority" | "weight" | "due_date">> & { assignee_ids?: string[] }) =>
    api<TaskDetail>(`/tasks/${id}`, { method: "PATCH", body }),
  claim: (id: string) => api<TaskDetail>(`/tasks/${id}/claim`, { method: "POST" }),
  start: (id: string) => api<TaskDetail>(`/tasks/${id}/start`, { method: "POST" }),
  submit: (id: string, body: { pr_url: string; note: string }) => api<TaskDetail>(`/tasks/${id}/submit`, { method: "POST", body }),
  comment: (id: string, body: string) => api<TaskDetail["comments"][number]>(`/tasks/${id}/comments`, { method: "POST", body: { body } }),
  queue: () => api<QueueItem[]>("/review/queue"),
  reviewTask: (id: string, body: ReviewBody) => api<TaskDetail>(`/review/tasks/${id}`, { method: "POST", body }),
  reviewMilestone: (id: string, body: ReviewBody) => api<Workspace>(`/review/milestones/${id}`, { method: "POST", body }),
  deliver: (id: string, body: { comments: string; rating: number }) =>
    api<Workspace>(`/review/projects/${id}/deliver`, { method: "POST", body }),
  resume: (id: string, note: string) =>
    api<Workspace>(`/review/projects/${id}/resume`, { method: "POST", body: { note } }),
  linkRepo: (id: string, github_repo: string) =>
    api<Workspace>(`/review/projects/${id}/repo`, { method: "PUT", body: { github_repo } }),
};

// ---------- Sprint 7: team projects ----------

export type TeamMember = {
  assignment_id: string;
  programmer_id: string;
  full_name: string;
  github_username: string;
  seat_id: string;
  role_title: string;
  is_lead: boolean;
  is_backup: boolean;
  status: "active" | "completed" | "withdrawn" | "replaced";
  leave_reason: "" | "withdrew" | "excused" | "inactive" | "removed";
  joined_at: string;
  seat_weight: number;
  done_weight: number;
  open_weight: number;
  share: number;
  imbalanced: boolean;
};
export type TeamSeat = { id: string; role_title: string; is_lead: boolean; weight_percent: number; required_level: string; status: "open" | "filled" | "vacant" };
export type Team = {
  mode: "solo" | "team";
  my_role: Workspace["my_role"];
  is_lead: boolean;
  done_weight: number;
  members: TeamMember[];
  seats: TeamSeat[];
  can_withdraw: boolean;
};
export type Backup = {
  application_id: string;
  programmer_id: string;
  full_name: string;
  level: string;
  slug: string;
  motivation: string;
  score: number;
  breakdown: Record<string, number>;
  source: "runner_up" | "new";
  blocked: string[];
};

export const teams = {
  get: (projectId: string) => api<Team>(`/projects/${projectId}/team`),
  withdraw: (projectId: string, note: string) => api<Team>(`/projects/${projectId}/withdraw`, { method: "POST", body: { note } }),
  remove: (assignmentId: string, reason: "inactive" | "removed", note: string) =>
    api<Team>(`/review/assignments/${assignmentId}/remove`, { method: "POST", body: { reason, note } }),
  excuse: (assignmentId: string, note: string) =>
    api<Team>(`/review/assignments/${assignmentId}/excuse`, { method: "POST", body: { note } }),
  backups: (seatId: string) => api<Backup[]>(`/review/seats/${seatId}/backups`),
  reopen: (seatId: string) => api<TeamSeat>(`/review/seats/${seatId}/reopen`, { method: "POST" }),
};

// ---------- Sprint 4: closing, points, levels, certificates ----------

export type Certificate = CompletedProject & {
  kind: string;
  programmer_name: string;
  reviewer_name: string;
  issued_at: string;
  revoked: boolean;
};
export type VerifiedCertificate = Certificate & { revoked_reason: string; profile_slug: string | null };

export type Closing = {
  status: string;
  my_role: string;
  delivered_at: string | null;
  accept_deadline: string | null;
  warranty_ends_at: string | null;
  closed_at: string | null;
  ownership_transferred_at: string | null;
  can_accept: boolean;
  can_rate_client: boolean;
  client_rating: number | null;
  my_certificate: Certificate | null;
};

export type PointsBreakdown = {
  points: number;
  base: number;
  days_late: number;
  time: number;
  reviewer_rating: number;
  client_rating: number | null;
  quality: number;
  share: number;
  team_bonus: number;
  first_pass: boolean;
  first_pass_bonus: number;
};

export type Progress = {
  level: string;
  total_points: number;
  stats: { points: number; projects: number; team_projects: number; avg: number | null };
  next_level: string | null;
  requirements: { key: string; needed: number; have: number | null; met: boolean }[];
  history: { from_level: string; to_level: string; created_at: string }[];
  entries: {
    id: string;
    kind: string;
    points: number;
    project_title: string | null;
    breakdown: Partial<PointsBreakdown>;
    note: string;
    created_at: string;
  }[];
  certificates: Certificate[];
};

export type RatingBody = { quality: number; timeliness: number; comment: string };

export const progress = {
  closing: (id: string) => api<Closing>(`/projects/${id}/closing`),
  accept: (id: string, body: RatingBody) => api<Closing>(`/projects/${id}/accept`, { method: "POST", body }),
  rateClient: (id: string, body: RatingBody) =>
    api<Closing>(`/projects/${id}/rate-client`, { method: "POST", body }),
  mine: () => api<Progress>("/me/progress"),
};

// ---------- Sprint 5: notifications, chat, account emails ----------

export type AppNotification = {
  id: string;
  kind: string;
  title: string;
  body: string;
  url: string;
  read: boolean;
  created_at: string;
};
export type ChatRoom = "team" | "client";
export type ChatMessage = {
  id: string;
  room: ChatRoom;
  author_id: string;
  author_name: string;
  body: string;
  created_at: string;
  mine?: boolean;
};

export const notifications = {
  list: (unreadOnly = false) =>
    api<{ unread: number; items: AppNotification[] }>(`/notifications${unreadOnly ? "?unread_only=true" : ""}`),
  read: (ids: string[]) => api<void>("/notifications/read", { method: "POST", body: { ids } }),
  readAll: () => api<void>("/notifications/read", { method: "POST", body: { all: true } }),
};

export const chat = {
  rooms: (projectId: string) => api<{ rooms: ChatRoom[] }>(`/projects/${projectId}/chat`),
  history: (projectId: string, room: ChatRoom) => api<ChatMessage[]>(`/projects/${projectId}/chat/${room}`),
  send: (projectId: string, room: ChatRoom, body: string) =>
    api<ChatMessage>(`/projects/${projectId}/chat/${room}`, { method: "POST", body: { body } }),
};

export const accountEmails = {
  resendVerification: () => api<void>("/auth/verify-email/send", { method: "POST" }),
  verify: (token: string) => api<void>("/auth/verify-email", { method: "POST", body: { token } }),
  requestReset: (email: string, turnstile_token?: string) =>
    api<void>("/auth/password-reset", { method: "POST", body: { email, turnstile_token } }),
  confirmReset: (uid: string, token: string, new_password: string) =>
    api<void>("/auth/password-reset/confirm", { method: "POST", body: { uid, token, new_password } }),
};

/** WebSocket URL on the API host (ws:// locally, wss:// behind Cloudflare). */
export function wsUrl(path: string): string {
  return `${API_URL.replace(/^http/, "ws")}${path}`;
}

// ---------- Sprint 6: audits, reviewer quality, disputes, metrics ----------

export type Audit = {
  id: string;
  selected_reason: "new_reviewer" | "under_watch" | "random_sample";
  reviewer_name: string;
  project_id: string;
  project_title: string;
  target_kind: string;
  target_title: string;
  task_id: string | null;
  pr_url: string;
  review_comments: string;
  review_rating: number | null;
  reviewed_at: string;
  agrees: boolean | null;
  notes: string;
  auditor_name: string | null;
  decided_at: string | null;
};
export type ReviewerQuality = {
  reviewer_id: string;
  reviewer_name: string;
  approvals_count: number;
  audited_count: number;
  audit_agree_rate: number | null;
  disputes_lost: number;
  avg_client_rating: number | null;
  quality_score: number | null;
  under_watch: boolean;
  audit_rate: number;
};
export type MyReviewerStats = ReviewerQuality & { threshold: number; recover_at: number; recent_audits: Audit[] };

export type Metrics = {
  generated_at: string;
  projects: { total: number; by_status: Record<string, number>; delivered: number; closed: number };
  clients: { rated_projects: number; positive_rate: number | null; with_delivered_project: number; repeat_rate: number | null };
  execution: { first_pass_rate: number | null; avg_review_rounds: number; on_time_rate: number | null };
  programmers: {
    registered: number;
    active: number;
    applied: number;
    selected: number;
    certified: number;
    by_level: Record<string, number>;
  };
  reviews: { approvals: number; audited: number; pending_audits: number; sample_rate: number | null; agree_rate: number | null };
  disputes: { open: number; resolved: number; by_against: Record<string, number> };
  ai?: { requests_30d: number; failed_30d: number; cost_usd_30d: number; by_kind: Record<string, { requests: number; cost_usd: number }> };
  hire_conversion: number | null;
};

export const quality = {
  audits: (done = false) => api<Audit[]>(`/admin/audits${done ? "?done=true" : ""}`),
  decide: (id: string, agrees: boolean, notes: string) =>
    api<Audit>(`/admin/audits/${id}`, { method: "POST", body: { agrees, notes } }),
  reviewers: () => api<ReviewerQuality[]>("/admin/reviewers/quality"),
  metrics: () => api<{ now: Metrics; history: { day: string; data: Metrics }[] }>("/admin/metrics"),
  mine: () => api<MyReviewerStats>("/me/reviewer-stats"),
};

export type DisputeReason = "delay" | "quality" | "rejection" | "reviewer_conflict" | "payment" | "other";
export type DisputeOutcome = "continue_work" | "accept_delivery" | "back_to_warranty" | "cancel_project";
export type DisputeAgainst = "programmers" | "client" | "reviewer" | "none";
export type Dispute = {
  id: string;
  project_id: string;
  project_title: string;
  reason_kind: DisputeReason;
  reason_label: string;
  description: string;
  opened_by_name: string;
  arbiter_name: string;
  status: "open" | "under_review" | "resolved";
  project_status_before: string;
  outcome: DisputeOutcome | "";
  against: DisputeAgainst | "";
  decision: string;
  decided_at: string | null;
  created_at: string;
};
export type DisputeDetail = Dispute & {
  messages: { id: string; author_name: string; body: string; created_at: string; by_arbiter: boolean }[];
  can_decide: boolean;
  allowed_outcomes: DisputeOutcome[];
};

export const disputes = {
  list: (project?: string) => api<Dispute[]>(`/disputes${project ? `?project=${project}` : ""}`),
  get: (id: string) => api<DisputeDetail>(`/disputes/${id}`),
  open: (projectId: string, body: { reason_kind: DisputeReason; description: string }) =>
    api<DisputeDetail>(`/projects/${projectId}/disputes`, { method: "POST", body }),
  message: (id: string, body: string) => api<DisputeDetail>(`/disputes/${id}/messages`, { method: "POST", body: { body } }),
  decide: (id: string, body: { outcome: DisputeOutcome; against: DisputeAgainst; decision: string }) =>
    api<DisputeDetail>(`/disputes/${id}/decide`, { method: "POST", body }),
};

// ---------- Sprint 8: AI (advisory only) ----------

export type AIFinding = { severity: "critical" | "major" | "minor" | "info"; file: string; line: number; title: string; detail: string; suggestion: string };
export type AIPreReview = {
  id: string;
  round: number;
  pr_url: string;
  status: "pending" | "done" | "failed" | "skipped";
  summary: string;
  verdict: "" | "ready" | "needs_changes";
  findings: AIFinding[];
  severity_max: string;
  skipped_files: string[];
  error: string;
  created_at: string;
};
export type DraftTask = { title: string; description: string; priority: "high" | "medium" | "low"; weight: 1 | 2 | 3; seat: string };
export type AssistantState = {
  enabled: boolean;
  limit: number;
  used: number;
  left: number;
  messages: { role: "user" | "assistant"; body: string; created_at: string }[];
};

export const aiApi = {
  status: () => api<{ enabled: boolean }>("/ai/status"),
  reviews: (taskId: string) => api<AIPreReview[]>(`/tasks/${taskId}/ai-reviews`),
  retry: (taskId: string) => api<AIPreReview>(`/tasks/${taskId}/ai-reviews/retry`, { method: "POST" }),
  draft: (projectId: string, body: { milestone_id: string; notes: string }) =>
    api<{ tasks: DraftTask[]; notes: string }>(`/projects/${projectId}/tasks/ai-draft`, { method: "POST", body }),
  assistant: (taskId: string) => api<AssistantState>(`/tasks/${taskId}/assistant`),
  /** Streams the answer: onText gets each chunk as it arrives. */
  async ask(taskId: string, message: string, onText: (chunk: string) => void): Promise<void> {
    const res = await fetch(`${API_URL}/api/v1/tasks/${taskId}/assistant`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json", "X-CSRFToken": await getCsrfToken() },
      body: JSON.stringify({ message }),
    });
    if (!res.ok || !res.body) {
      const err = ((await res.json().catch(() => null)) ?? {}) as Partial<ApiErrorBody>;
      if (err.code === "csrf_failed") csrfToken = null;
      throw new ApiError(res.status, err.code ?? "http_error", err.message ?? res.statusText, err.details ?? {});
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      onText(decoder.decode(value, { stream: true }));
    }
  },
};

// ---------- Sprint 9: tracks, skill requests, candidates, hiring ----------

export type LevelKey = "beginner" | "experienced" | "trusted";
export type SkillRequest = {
  id: string;
  organization_id: string;
  organization_name: string;
  technologies: string[];
  role_title: string;
  target_level: LevelKey;
  expected_hires: number;
  timeframe_weeks: number;
  scenarios: string;
  contact_name: string;
  status: "submitted" | "approved" | "merged" | "rejected" | "fulfilled" | "closed";
  admin_note: string;
  track_id: string | null;
  track_title: string | null;
  created_at: string;
};
export type TrackProject = { project_id: string; title: string; category: string; status: string; order: number; my_status: string | null };
export type Track = {
  id: string;
  title: string;
  description: string;
  technologies: string[];
  target_level: LevelKey;
  seats: number;
  taken: number;
  waitlist: number;
  status: "designing" | "enrolling" | "running" | "completed" | "archived";
  first_look_until: string | null;
  projects_count: number;
  my_status: "enrolled" | "waitlisted" | "completed" | "dropped" | null;
};
export type TrackDetail = Track & {
  projects: TrackProject[];
  my_done: number;
  blocks: string[];
  block_messages: string[];
  requested_by_me: boolean;
};
export type AdminTrack = Track & { requests: SkillRequest[]; projects: TrackProject[] };
export type Candidate = {
  token: string;
  label: string;
  level: LevelKey;
  score: number;
  breakdown: Record<string, number>;
  projects_completed: number;
  avg_rating: number | null;
  technologies: string[];
  track_status: string | null;
  track_done: number | null;
  track_total: number | null;
};
export type EngagementKind = "interview" | "paid_project" | "job_offer";
export type Engagement = {
  id: string;
  organization_id: string;
  organization_name: string;
  organization_verified: boolean;
  candidate_label: string;
  contact: { full_name: string; email: string; public_slug: string; github_username: string } | null;
  kind: EngagementKind;
  track_title: string | null;
  message: string;
  status: "sent" | "accepted" | "declined" | "expired" | "withdrawn";
  expires_at: string;
  responded_at: string | null;
  response_note: string;
  hire_id: string | null;
  hire_status: string | null;
  created_at: string;
};
export type Hire = {
  id: string;
  organization_id: string;
  organization_name: string;
  programmer_name: string;
  source: string;
  track_title: string | null;
  role_title: string;
  level_at_hire: LevelKey;
  start_date: string;
  status: string;
  currency: string;
  base_fee: number | null;
  discount_percent: number;
  fee_amount: number | null;
  fee_breakdown: { hire_number?: number; own_track?: boolean };
  fee_due_at: string | null;
  guarantee_ends_at: string | null;
  replacement_reason: string;
  admin_note: string;
  reported_by_programmer: boolean;
  created_at: string;
};
export type SkillRequestIn = {
  organization_id: string;
  technologies: string[];
  role_title: string;
  target_level: LevelKey;
  expected_hires: number;
  timeframe_weeks: number;
  scenarios: string;
};
export type HireIn = { engagement_id: string; start_date: string; role_title: string; currency: "IQD" | "USD" };

const POST = (body: unknown = {}) => ({ method: "POST", body });

export const talent = {
  tracks: () => api<Track[]>("/tracks"),
  track: (id: string) => api<TrackDetail>(`/tracks/${id}`),
  enroll: (id: string) => api<TrackDetail>(`/tracks/${id}/enroll`, POST()),
  drop: (id: string) => api<TrackDetail>(`/tracks/${id}/drop`, POST()),

  mySkillRequests: () => api<SkillRequest[]>("/me/skill-requests"),
  requestSkill: (body: SkillRequestIn) => api<SkillRequest>("/skill-requests", POST(body)),
  trackCandidates: (trackId: string, orgId: string) =>
    api<Candidate[]>(`/tracks/${trackId}/candidates?organization_id=${orgId}`),
  search: (orgId: string, tech: string[], level: string) => {
    const q = new URLSearchParams({ organization_id: orgId });
    tech.forEach((s) => q.append("tech", s));
    if (level) q.set("level", level);
    return api<Candidate[]>(`/candidates?${q}`);
  },

  engagements: (side: "programmer" | "organization") => api<Engagement[]>(`/me/engagements?side=${side}`),
  engage: (body: { organization_id: string; candidate: string; kind: EngagementKind; message: string; track_id?: string }) =>
    api<Engagement>("/engagements", POST(body)),
  accept: (id: string, note = "") => api<Engagement>(`/engagements/${id}/accept`, POST({ note })),
  decline: (id: string, note = "") => api<Engagement>(`/engagements/${id}/decline`, POST({ note })),
  withdraw: (id: string) => api<Engagement>(`/engagements/${id}/withdraw`, POST()),

  hires: (side: "programmer" | "organization") => api<Hire[]>(`/me/hires?side=${side}`),
  reportHire: (body: HireIn) => api<Hire>("/hires", POST(body)),
  confirmHire: (id: string) => api<Hire>(`/hires/${id}/confirm`, POST()),
  disputeHire: (id: string, note: string) => api<Hire>(`/hires/${id}/dispute`, POST({ note })),
  replacement: (id: string, note: string) => api<Hire>(`/hires/${id}/replacement`, POST({ note })),

  admin: {
    requests: (status = "") => api<SkillRequest[]>(`/admin/skill-requests${status ? `?status=${status}` : ""}`),
    decide: (id: string, approve: boolean, note: string) =>
      api<SkillRequest>(`/admin/skill-requests/${id}/decide`, POST({ approve, note })),
    tracks: () => api<AdminTrack[]>("/admin/tracks"),
    createTrack: (body: { title: string; description: string; technologies: string[]; target_level: LevelKey; request_ids: string[] }) =>
      api<AdminTrack>("/admin/tracks", POST(body)),
    attach: (id: string, request_ids: string[]) => api<AdminTrack>(`/admin/tracks/${id}/requests`, POST({ request_ids })),
    addProject: (id: string, project_id: string, order: number) =>
      api<AdminTrack>(`/admin/tracks/${id}/projects`, POST({ project_id, order })),
    removeProject: (id: string, projectId: string) =>
      api<AdminTrack>(`/admin/tracks/${id}/projects/${projectId}`, { method: "DELETE" }),
    setStatus: (id: string, to: Track["status"]) => api<AdminTrack>(`/admin/tracks/${id}/status`, POST({ to })),
    hires: () => api<Hire[]>("/admin/hires"),
    hireStatus: (id: string, to: string, note: string) => api<Hire>(`/admin/hires/${id}/status`, POST({ to, note })),
  },
};

// ---------- Sprint 10: money (ledger, escrow, wallets, payouts) ----------

export type PayMethod = "zaincash" | "fastpay" | "qicard" | "bank" | "manual";
export type Deposit = {
  id: string;
  project_id: string;
  project_title: string;
  currency: string;
  declared_amount: number;
  confirmed_amount: number | null;
  method: PayMethod;
  reference: string;
  note: string;
  status: "pending" | "confirmed" | "rejected";
  admin_note: string;
  submitted_by: string;
  created_at: string;
};
export type Movement = { kind: string; kind_label: string; amount: number; memo: string; created_at: string };
export type Escrow = {
  currency: string;
  price: number;
  required: number;
  priority_requested: boolean;
  priority_fee: number | null;
  priority_fee_offered: number | null;
  priority_paid: boolean;
  priority_queued_at: string | null;
  priority_window_ends_at: string | null;
  held: number;
  deposited: number;
  released: number;
  refunded: number;
  pool: number;
  deposits: Deposit[];
  movements: Movement[];
};
export type Wallet = { kind: "programmer_wallet" | "reviewer_wallet"; currency: string; balance: number; reserved: number; available: number };
export type LedgerRow = Movement & { wallet: string; currency: string; project_title: string | null };
export type Payout = {
  id: string;
  user_name: string;
  currency: string;
  amount: number;
  method: PayMethod;
  destination_hint: string;
  status: "requested" | "approved" | "paid" | "rejected" | "cancelled";
  reference: string;
  admin_note: string;
  created_at: string;
  paid_at: string | null;
};
export type PaymentsSummary = {
  totals: { currency: string; platform_revenue: number; escrow: number; quality_pools: number; wallets: number; external: number; balanced: boolean }[];
  unsettled: { project_id: string; title: string; currency: string; escrow: number; pool: number }[];
  pending_deposits: number;
  pending_payouts: number;
  rate: ExchangeRate | null;
  revenue_iqd_approx: number | null;
  queued_priority: number;
};
export type ExchangeRate = { id: string; effective_on: string; iqd_per_usd: number; source: string; created_by: string; created_at: string };
export type PricingRow = {
  id: string;
  currency: "IQD" | "USD";
  effective_from: string;
  min_price_beginner: number;
  min_price_intermediate: number;
  hiring_fee_base: number | null;
  priority_fee: number | null;
  current: boolean;
};
export type PriceHint = { currency: string; floor: number; low: number; suggested: number; high: number; reasoning: string };

export const money = {
  escrow: (projectId: string) => api<Escrow>(`/projects/${projectId}/escrow`),
  setPriority: (projectId: string, enabled: boolean) => api<Escrow>(`/projects/${projectId}/priority`, POST({ enabled })),
  priceHint: (body: {
    currency: string;
    difficulty: string;
    mode: string;
    expected_duration_days: number;
    seats: number;
    technologies: string[];
    title: string;
    summary: string;
    description: string;
  }) => api<PriceHint>("/ai/price-suggestion", POST(body)),
  deposit: (projectId: string, body: { amount: number; method: PayMethod; reference: string; note: string }) =>
    api<Deposit>(`/projects/${projectId}/deposits`, POST(body)),
  release: (milestoneId: string) => api<{ status: string }>(`/milestones/${milestoneId}/release`, POST()),
  wallets: () => api<Wallet[]>("/me/wallets"),
  ledger: () => api<LedgerRow[]>("/me/ledger"),
  payouts: () => api<Payout[]>("/me/payouts"),
  requestPayout: (body: { currency: string; amount: number; method: PayMethod; destination: string; wallet: Wallet["kind"] }) =>
    api<Payout>("/me/payouts", POST(body)),
  cancelPayout: (id: string) => api<Payout>(`/me/payouts/${id}/cancel`, POST()),
  admin: {
    summary: () => api<PaymentsSummary>("/admin/payments/summary"),
    deposits: (status = "") => api<Deposit[]>(`/admin/payments/deposits${status ? `?status=${status}` : ""}`),
    confirm: (id: string, amount: number, note: string) => api<Deposit>(`/admin/payments/deposits/${id}/confirm`, POST({ amount, note })),
    reject: (id: string, note: string) => api<Deposit>(`/admin/payments/deposits/${id}/reject`, POST({ note })),
    payouts: (status = "") => api<Payout[]>(`/admin/payments/payouts${status ? `?status=${status}` : ""}`),
    destination: (id: string) => api<{ destination: string }>(`/admin/payments/payouts/${id}/destination`),
    decide: (id: string, to: "approved" | "paid" | "rejected", reference: string, note: string) =>
      api<Payout>(`/admin/payments/payouts/${id}/decide`, POST({ to, reference, note })),
    refund: (projectId: string, amount: number, note: string) =>
      api<{ held: number }>(`/admin/payments/projects/${projectId}/refund`, POST({ amount, note })),
    pricing: () => api<PricingRow[]>("/admin/payments/pricing"),
    addPricing: (body: Omit<PricingRow, "id" | "current" | "effective_from"> & { effective_from?: string }) =>
      api<PricingRow>("/admin/payments/pricing", POST(body)),
    rates: () => api<ExchangeRate[]>("/admin/payments/rates"),
    addRate: (body: { effective_on: string; iqd_per_usd: number; source: string }) => api<ExchangeRate>("/admin/payments/rates", POST(body)),
    settle: (projectId: string) => api<{ held: number; pool: number }>(`/admin/payments/projects/${projectId}/settle`, POST()),
  },
};
