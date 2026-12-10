"use client";

import { useEffect, useState } from "react";
import { ProjectCard } from "@/components/project-card";
import { Button, ButtonLink, Card } from "@/components/ui";
import { projects, type ProjectCard as P } from "@/lib/api";
import { t } from "@/lib/i18n";

const TABS = [
  ["pending_review", "بانتظار المراجعة"],
  ["changes_requested", "طُلب تعديل"],
  ["awaiting_deposit", "بانتظار الإيداع"],
  ["open", "منشورة"],
  ["in_progress", "قيد التنفيذ"],
  ["draft", "مسودات"],
] as const;

export function AdminQueue() {
  const [tab, setTab] = useState<string>("pending_review");
  const [list, setList] = useState<P[] | null>(null);

  useEffect(() => {
    projects.adminQueue(tab).then(setList);
  }, [tab]);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">طابور المشاريع</h1>
        <ButtonLink href="/client/projects/new" variant="ghost">مشروع تدريبي جديد</ButtonLink>
      </div>
      <div className="flex flex-wrap gap-2">
        {TABS.map(([k, label]) => (
          <Button key={k} variant={tab === k ? "primary" : "ghost"} onClick={() => { setList(null); setTab(k); }}>
            {label}
          </Button>
        ))}
      </div>
      {!list ? (
        <p className="text-muted">{t.loading}</p>
      ) : list.length === 0 ? (
        <Card><p className="text-muted">ماكو مشاريع هنا.</p></Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {list.map((p) => <ProjectCard key={p.id} p={p} href={`/admin/projects/${p.id}`} showStatus />)}
        </div>
      )}
    </div>
  );
}
