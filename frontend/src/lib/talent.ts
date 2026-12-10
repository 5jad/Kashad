export const SKILL_REQUEST_STATUS: Record<string, string> = {
  submitted: "بانتظار الإدارة",
  approved: "مقبول، نجهز مسار",
  merged: "داخل بمسار",
  rejected: "مرفوض",
  fulfilled: "تحقق",
  closed: "مغلق",
};
export const TRACK_STATUS: Record<string, string> = {
  designing: "قيد التصميم",
  enrolling: "التسجيل مفتوح",
  running: "شغّال",
  completed: "مكتمل",
  archived: "مؤرشف",
};
export const ENROLLMENT_STATUS: Record<string, string> = {
  enrolled: "مسجّل",
  waitlisted: "قائمة انتظار",
  completed: "أكملت المسار",
  dropped: "انسحبت",
};
export const ENGAGEMENT_KIND: Record<string, string> = {
  interview: "مقابلة",
  paid_project: "مشروع مدفوع",
  job_offer: "عرض وظيفة",
};
export const ENGAGEMENT_STATUS: Record<string, string> = {
  sent: "بانتظار الرد",
  accepted: "مقبول",
  declined: "اعتذر",
  expired: "انتهت المدة",
  withdrawn: "مسحوب",
};
export const HIRE_STATUS: Record<string, string> = {
  reported: "بانتظار تأكيد الشركة",
  confirmed: "مؤكد",
  fee_due: "الرسم مستحق",
  fee_paid: "الرسم مدفوع",
  replacement_requested: "طلب بديل",
  replaced: "تم التبديل",
  waived: "معفى",
  disputed: "قيد المراجعة",
};
export const HIRE_SOURCE: Record<string, string> = {
  track: "من مسار",
  project: "من مشروع",
  direct: "مباشر",
  self_reported: "بلّغ عنه المبرمج",
};
export const BREAKDOWN: Record<string, string> = {
  tech_match: "مطابقة التقنيات",
  quality: "الجودة",
  reliability: "الالتزام",
  team_experience: "العمل الجماعي",
  level: "المستوى",
};

export const PAY_METHOD: Record<string, string> = {
  zaincash: "زين كاش",
  fastpay: "FastPay",
  qicard: "كي كارد",
  bank: "تحويل بنكي",
  manual: "يدوي",
};
export const DEPOSIT_STATUS: Record<string, string> = { pending: "بانتظار التأكيد", confirmed: "مؤكد", rejected: "مرفوض" };
export const PAYOUT_STATUS: Record<string, string> = {
  requested: "مطلوب",
  approved: "موافق عليه",
  paid: "انصرف",
  rejected: "مرفوض",
  cancelled: "ملغي",
};
export const WALLET_KIND: Record<string, string> = { programmer_wallet: "محفظة البرمجة", reviewer_wallet: "محفظة المراجعة" };
