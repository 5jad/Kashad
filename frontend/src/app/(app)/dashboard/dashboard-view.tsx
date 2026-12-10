"use client";

import { useEffect, useState } from "react";
import { useMe } from "@/components/app-shell";
import { Badge, ButtonLink, Card } from "@/components/ui";
import { assessments, orgs, profile, type AssessmentState, type MyProfile, type Organization } from "@/lib/api";
import { t } from "@/lib/i18n";

export function DashboardView() {
  const { me } = useMe();
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold">{t.welcome}، {me.full_name}</h1>
      {me.roles.includes("programmer") && <ProgrammerSteps />}
      {me.roles.includes("client") && <ClientSummary />}
    </div>
  );
}

function ProgrammerSteps() {
  const [p, setP] = useState<MyProfile | null>(null);
  const [entry, setEntry] = useState<AssessmentState | null>(null);

  useEffect(() => {
    profile.get().then(setP);
    assessments.state("entry").then(setEntry);
  }, []);

  if (!p || !entry) return <p className="text-muted">{t.loading}</p>;

  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Card>
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">ملفك الشخصي</h2>
          <Badge tone={p.completeness === 100 ? "brand" : "muted"}>{p.completeness}%</Badge>
        </div>
        <div className="mt-4 h-2 overflow-hidden rounded-full bg-bg">
          <div className="h-full bg-brand transition-all" style={{ width: `${p.completeness}%` }} />
        </div>
        <p className="mt-4 text-sm text-muted">
          الجامعة، سنة التخرج، GitHub، نبذة، والتقنيات اللي تعرفها. هذا اللي تشوفه الشركات.
        </p>
        <div className="mt-5"><ButtonLink href="/me/profile" variant="ghost">عدّل ملفك</ButtonLink></div>
      </Card>

      <Card>
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">تقييم التسجيل</h2>
          <Badge tone={entry.passed ? "brand" : "muted"}>{t.programmerStatus[p.status] ?? p.status}</Badge>
        </div>
        <p className="mt-4 text-sm leading-7 text-muted">{entryText(entry)}</p>
        {!entry.passed && (
          <div className="mt-5">
            <ButtonLink href="/assessment/entry">
              {entry.current?.status === "in_progress" ? "كمّل التقييم" : "روح للتقييم"}
            </ButtonLink>
          </div>
        )}
        {entry.passed && (
          <p className="mt-4 text-sm">
            المستوى: <span className="text-brand">{t.levels[p.level]}</span> · النقاط: {p.total_points}
          </p>
        )}
        {entry.passed && (
          <div className="mt-5"><ButtonLink href="/projects">تصفح المشاريع المفتوحة</ButtonLink></div>
        )}
      </Card>
    </div>
  );
}

function entryText(s: AssessmentState): string {
  if (s.passed) return "اجتزت تقييم التسجيل. تكدر تقدّم على المشاريع لما تنفتح.";
  if (s.current?.status === "in_progress") return "عندك تقييم مفتوح والوقت يمشي.";
  if (s.current?.status === "submitted") return "سلّمت التقييم، وهو بانتظار التصحيح من المشرف.";
  if (s.reason === "retry_later") return "تكدر تعيد التقييم بعد فترة الانتظار.";
  return "تحدي برمجي قصير (حوالي ساعة) يحدد جاهزيتك قبل ما تقدّم على المشاريع.";
}

function ClientSummary() {
  const [list, setList] = useState<Organization[] | null>(null);
  useEffect(() => {
    orgs.mine().then(setList);
  }, []);
  if (!list) return <p className="text-muted">{t.loading}</p>;
  return (
    <Card>
      <h2 className="font-semibold">منظماتك</h2>
      <ul className="mt-4 flex flex-col gap-2">
        {list.map((o) => (
          <li key={o.id} className="flex items-center justify-between rounded-lg border border-line px-4 py-3">
            <span>{o.name}</span>
            <span className="flex gap-2">
              <Badge tone="muted">{o.kind === "company" ? "شركة" : "فرد"}</Badge>
              {o.verified && <Badge>موثّقة</Badge>}
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-4 text-sm text-muted">نشر المشاريع ينفتح بالسبرنت الجاي.</p>
      <div className="mt-5 flex flex-wrap gap-3">
        <ButtonLink href="/client/projects/new">اطرح مشروع</ButtonLink>
        <ButtonLink href="/org" variant="ghost">إدارة المنظمات</ButtonLink>
      </div>
    </Card>
  );
}
