import type { Price } from "./api";

export const CATEGORY: Record<string, string> = { training: "تدريبي", free: "مجاني", paid: "مدفوع" };
export const MODE: Record<string, string> = { solo: "فردي", team: "تعاوني" };
export const DIFFICULTY: Record<string, string> = { beginner: "مبتدئ", intermediate: "متوسط" };
export const PROJECT_STATUS: Record<string, string> = {
  draft: "مسودة",
  pending_review: "بانتظار مراجعة الإدارة",
  changes_requested: "يحتاج تعديل",
  rejected: "مرفوض",
  awaiting_deposit: "بانتظار الإيداع",
  open: "مفتوح للتقديم",
  selecting: "جاري الاختيار",
  in_progress: "قيد التنفيذ",
  at_risk: "متأخر",
  final_review: "المراجعة النهائية",
  delivered: "مُسلّم — بانتظار استلام العميل",
  rated: "مُستلَم",
  warranty: "بفترة الضمان",
  closed: "مُغلق ومكتمل",
  disputed: "عليه نزاع",
  cancelled: "ملغي",
};
export const APPLICATION_STATUS: Record<string, string> = {
  submitted: "مُقدّم",
  shortlisted: "قائمة مختصرة",
  accepted: "مقبول ✓",
  rejected: "ما انقبل",
  withdrawn: "مسحوب",
};
export const BLOCK_REASON: Record<string, string> = {
  project_closed: "المشروع مو مفتوح للتقديم.",
  seat_taken: "المقعد انشغل.",
  alumni: "الخريجين ما يقدمون على المدفوع.",
  inactive_or_waitlisted: "لازم تجتاز تقييم التسجيل أول.",
  cooldown: "حسابك بفترة انتظار.",
  active_limit: "وصلت حد المشاريع النشطة لمستواك.",
  level_too_low: "مستواك أقل من المطلوب.",
  level_ceiling: "المدفوع لمستواك بالضبط، حتى تبقى فرص للأقل منك.",
  needs_one_completed_project: "كمّل مشروع تدريبي أو مجاني أول.",
  git_required: "التعاوني يحتاج اجتياز تقييم Git.",
  already_applied: "عندك تقديم على هالمشروع.",
  left_before: "طلع من هالمشروع قبل.",
  track_only: "هالمشروع للمسجلين بالمسار بس.",
  consecutive_priority: "آخر مشروع إلك كان أولوية؛ ما تاخذ مشروعين أولوية ورا بعض.",
  priority_window: "أول 48 ساعة للأنسب 30% بس؛ ارجعله بعدين.",
};

// Amounts are integers in the smallest unit: IQD = dinar, USD = cent.
export function formatMoney(amount: number, currency: string): string {
  if (currency === "USD") {
    return `$${(amount / 100).toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;
  }
  return `${amount.toLocaleString("en-US")} د.ع`;
}

export function toMinor(value: string, currency: string): number | null {
  const n = Number(value.replace(/,/g, ""));
  if (!Number.isFinite(n) || n <= 0) return null;
  return currency === "USD" ? Math.round(n * 100) : Math.round(n);
}

export function fromMinor(amount: number | null, currency: string | null): string {
  if (amount == null) return "";
  return currency === "USD" ? String(amount / 100) : String(amount);
}

export function priceRows(p: Price) {
  return [
    { label: "للمبرمجين (70%)", value: p.programmers, strong: true },
    { label: "للمراجع (10%)", value: p.reviewer },
    { label: "للمنصة (20%)", value: p.platform },
  ];
}

/** Same integer split as the backend: remainders stay with the programmers, never the platform. */
export function splitPrice(total: number, currency: "IQD" | "USD"): Price {
  const reviewer = Math.floor((total * 10) / 100);
  const platform = Math.floor((total * 20) / 100);
  return { currency, total, reviewer, platform, programmers: total - reviewer - platform, quality_pool: 0 };
}

export const TASK_STATUS: Record<string, string> = {
  todo: "للعمل",
  in_progress: "قيد العمل",
  in_review: "بانتظار المراجعة",
  done: "منجزة ✓",
};
export const MILESTONE_STATUS: Record<string, string> = {
  pending: "لم تبدأ",
  in_progress: "قيد العمل",
  in_review: "بانتظار اعتماد المرحلة",
  approved: "معتمدة ✓",
  released: "انصرف مبلغها",
};
export const PRIORITY: Record<string, string> = { high: "عالية", medium: "متوسطة", low: "منخفضة" };

export const formatDate = (iso: string) => new Date(iso).toLocaleDateString("ar-IQ", { dateStyle: "medium" });
export const formatDateTime = (iso: string) =>
  new Date(iso).toLocaleString("ar-IQ", { dateStyle: "medium", timeStyle: "short" });

export const DISPUTE_REASON: Record<string, string> = {
  delay: "تأخير",
  quality: "جودة الشغل",
  rejection: "رفض التسليم",
  reviewer_conflict: "خلاف ويا المشرف",
  payment: "الدفع",
  other: "غير ذلك",
};
export const DISPUTE_STATUS: Record<string, string> = { open: "مفتوح", under_review: "قيد النظر", resolved: "محسوم" };
export const DISPUTE_OUTCOME: Record<string, string> = {
  continue_work: "يرجع للتنفيذ",
  accept_delivery: "التسليم مقبول",
  back_to_warranty: "يرجع لفترة الضمان",
  cancel_project: "إلغاء المشروع",
};
export const DISPUTE_AGAINST: Record<string, string> = {
  programmers: "الفريق",
  client: "العميل",
  reviewer: "المشرف",
  none: "ما أحد",
};
export const AUDIT_REASON: Record<string, string> = {
  new_reviewer: "مراجع جديد",
  under_watch: "تحت تدقيق كامل",
  random_sample: "عينة عشوائية",
};
export const percent = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 100)}%`);

export const LEAVE_REASON: Record<string, string> = {
  withdrew: "انسحب",
  excused: "انسحب بعذر مقبول",
  inactive: "انقطع عن الشغل",
  removed: "أُبعد بقرار المشرف",
};
