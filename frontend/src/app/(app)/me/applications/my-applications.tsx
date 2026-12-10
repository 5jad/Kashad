"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, ButtonLink, Card, ErrorText } from "@/components/ui";
import { ApiError, projects, type MyApplication, type MyAssignment } from "@/lib/api";
import { t } from "@/lib/i18n";
import { APPLICATION_STATUS, PROJECT_STATUS } from "@/lib/projects";

const fetchAll = () => Promise.all([projects.myApplications(), projects.myAssignments()]);

export function MyApplications() {
  const [apps, setApps] = useState<MyApplication[] | null>(null);
  const [assignments, setAssignments] = useState<MyAssignment[]>([]);
  const [error, setError] = useState<string | null>(null);

  const apply = useCallback(([a, s]: [MyApplication[], MyAssignment[]]) => {
    setApps(a);
    setAssignments(s);
  }, []);
  const load = useCallback(() => fetchAll().then(apply), [apply]);

  useEffect(() => {
    fetchAll().then(apply);
  }, [apply]);

  async function withdraw(id: string) {
    setError(null);
    try {
      await projects.withdraw(id);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  if (!apps) return <p className="text-muted">{t.loading}</p>;
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold">تقديماتي</h1>

      {assignments.length > 0 && (
        <Card>
          <h2 className="font-semibold">مشاريعي</h2>
          <ul className="mt-4 flex flex-col gap-2">
            {assignments.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line px-4 py-3">
                <Link href={`/projects/${a.project_id}`} className="font-semibold hover:text-brand">{a.project_title}</Link>
                <span className="flex items-center gap-2 text-sm">
                  <span className="text-muted">{a.seat_title}{a.role === "lead" ? " · قائد" : ""}</span>
                  <Badge>{PROJECT_STATUS[a.project_status] ?? a.project_status}</Badge>
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      {apps.length === 0 ? (
        <Card>
          <p className="text-muted">ما قدّمت على أي مشروع بعد.</p>
          <div className="mt-4"><ButtonLink href="/projects">تصفح المشاريع</ButtonLink></div>
        </Card>
      ) : (
        <Card>
          <h2 className="font-semibold">التقديمات</h2>
          <ul className="mt-4 flex flex-col gap-2">
            {apps.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line px-4 py-3">
                <div>
                  <Link href={`/projects/${a.project_id}`} className="font-semibold hover:text-brand">{a.project_title}</Link>
                  <span className="text-sm text-muted"> · {a.seat_title}</span>
                </div>
                <span className="flex items-center gap-2">
                  <Badge tone={a.status === "accepted" ? "brand" : a.status === "rejected" ? "danger" : "muted"}>
                    {APPLICATION_STATUS[a.status]}
                  </Badge>
                  {(a.status === "submitted" || a.status === "shortlisted") && (
                    <Button variant="ghost" className="px-3 py-1 text-xs" onClick={() => withdraw(a.id)}>سحب</Button>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <ErrorText>{error}</ErrorText>
    </div>
  );
}
