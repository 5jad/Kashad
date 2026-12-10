"use client";

import { useEffect, useState } from "react";
import { ProjectCard } from "@/components/project-card";
import { ButtonLink, Card } from "@/components/ui";
import { projects, type ProjectCard as P } from "@/lib/api";
import { t } from "@/lib/i18n";

export function ClientProjects() {
  const [list, setList] = useState<P[] | null>(null);
  useEffect(() => {
    projects.mine().then(setList);
  }, []);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">مشاريعي</h1>
        <ButtonLink href="/client/projects/new">مشروع جديد</ButtonLink>
      </div>
      {!list ? (
        <p className="text-muted">{t.loading}</p>
      ) : list.length === 0 ? (
        <Card>
          <p className="leading-7 text-muted">
            ما عندك مشاريع بعد. اكتب فكرتك، والإدارة تراجعها وتقسمها لمقاعد، وبعدها تنشر للمبرمجين.
          </p>
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {list.map((p) => <ProjectCard key={p.id} p={p} href={`/client/projects/${p.id}`} showStatus />)}
        </div>
      )}
    </div>
  );
}
