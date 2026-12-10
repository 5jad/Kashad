"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, Card, ErrorText, Field, Textarea } from "@/components/ui";
import { ApiError, disputes, type Dispute, type DisputeReason } from "@/lib/api";
import { t } from "@/lib/i18n";
import { DISPUTE_REASON } from "@/lib/projects";

const OPENABLE = new Set(["in_progress", "at_risk", "final_review", "delivered", "warranty"]);

/** In the workspace: a link to the live dispute, or a folded form to open one. */
export function DisputeBox({ projectId, status, role }: { projectId: string; status: string; role: string }) {
  const router = useRouter();
  const [live, setLive] = useState<Dispute | null | undefined>(undefined);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    disputes
      .list(projectId)
      .then((xs) => setLive(xs.find((d) => d.status !== "resolved") ?? null))
      .catch(() => setLive(null));
  }, [projectId, status]);

  if (live === undefined) return null;
  if (live)
    return (
      <Card className="border-danger/60">
        <p className="text-sm">
          على المشروع نزاع ({live.reason_label}) والشغل متوقف لحد الحكم.{" "}
          <Link href={`/disputes/${live.id}`} className="text-brand underline">افتح النزاع</Link>
        </p>
      </Card>
    );
  if (!OPENABLE.has(status) || !["programmer", "client", "reviewer"].includes(role)) return null;

  return (
    <div>
      {!open ? (
        <button type="button" onClick={() => setOpen(true)} className="text-sm text-muted underline hover:text-danger">
          صار خلاف؟ افتح نزاع
        </button>
      ) : (
        <Card>
          <h2 className="font-semibold">فتح نزاع</h2>
          <p className="mt-1 text-sm leading-7 text-muted">
            الشغل يتوقف لحد ما يحكم المشرف (أو الإدارة إذا الخلاف ويا المشرف). جرّب المحادثة أول.
          </p>
          <form
            className="mt-4 flex flex-col gap-3"
            onSubmit={async (e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              setError(null);
              try {
                const d = await disputes.open(projectId, {
                  reason_kind: String(f.get("reason_kind")) as DisputeReason,
                  description: String(f.get("description")),
                });
                router.push(`/disputes/${d.id}`);
              } catch (err) {
                setError(err instanceof ApiError ? err.message : t.genericError);
              }
            }}
          >
            <Field label="السبب">
              <select name="reason_kind" className="rounded-lg border border-line bg-bg px-3 py-2">
                {Object.entries(DISPUTE_REASON).map(([k, v]) => (
                  <option key={k} value={k}>{v}</option>
                ))}
              </select>
            </Field>
            <Field label="شنو صار؟" hint="30 حرف على الأقل. اذكر التواريخ والتاسكات والروابط.">
              <Textarea name="description" rows={4} minLength={30} maxLength={5000} required />
            </Field>
            {error && <ErrorText>{error}</ErrorText>}
            <div className="flex gap-2">
              <Button type="submit" variant="danger">فتح النزاع</Button>
              <Button type="button" variant="ghost" onClick={() => setOpen(false)}>إلغاء</Button>
            </div>
          </form>
        </Card>
      )}
    </div>
  );
}
