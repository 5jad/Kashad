"use client";

import { useRouter } from "next/navigation";
import { Card } from "@/components/ui";
import { projects } from "@/lib/api";
import { ProjectForm } from "../project-form";

export function NewProject() {
  const router = useRouter();
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold">مشروع جديد</h1>
      <p className="leading-7 text-muted">
        ينحفظ كمسودة. تكدر تعدله براحتك، وبعدين ترسله لمراجعة الإدارة.
      </p>
      <Card>
        <ProjectForm
          submitLabel="حفظ المسودة"
          onSave={async (input) => {
            const p = await projects.create(input);
            router.push(`/client/projects/${p.id}`);
          }}
        />
      </Card>
    </div>
  );
}
