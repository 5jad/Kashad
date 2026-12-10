"use client";

import { useEffect, useState } from "react";
import { ProjectCard } from "@/components/project-card";
import { Card } from "@/components/ui";
import { projects, type ProjectCard as P } from "@/lib/api";
import { t } from "@/lib/i18n";

export function ReviewProjects() {
  const [list, setList] = useState<P[] | null>(null);
  useEffect(() => {
    projects.reviewList().then(setList);
  }, []);
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold">مشاريع أشرف عليها</h1>
      {!list ? (
        <p className="text-muted">{t.loading}</p>
      ) : list.length === 0 ? (
        <Card><p className="text-muted">ما عندك مشاريع حالياً. الإدارة تعيّنك على المشروع عند الموافقة عليه.</p></Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {list.map((p) => <ProjectCard key={p.id} p={p} href={`/review/projects/${p.id}`} showStatus />)}
        </div>
      )}
    </div>
  );
}
