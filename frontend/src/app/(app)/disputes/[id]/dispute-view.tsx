"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText, Field, Textarea } from "@/components/ui";
import { ApiError, disputes, type DisputeAgainst, type DisputeDetail, type DisputeOutcome } from "@/lib/api";
import { t } from "@/lib/i18n";
import { DISPUTE_AGAINST, DISPUTE_OUTCOME, DISPUTE_STATUS, PROJECT_STATUS, formatDateTime } from "@/lib/projects";

export function DisputeView({ id }: { id: string }) {
  const [d, setD] = useState<DisputeDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    disputes
      .get(id)
      .then(setD)
      .catch((err) => setError(err instanceof ApiError ? err.message : t.genericError));
  }, [id]);

  if (!d) return error ? <ErrorText>{error}</ErrorText> : <p className="text-muted">{t.loading}</p>;
  const resolved = d.status === "resolved";

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold">نزاع: {d.reason_label}</h1>
        <Badge tone={resolved ? "muted" : "danger"}>{DISPUTE_STATUS[d.status]}</Badge>
      </div>
      <Card>
        <p className="text-sm text-muted">
          <Link href={`/work/${d.project_id}`} className="text-brand underline">{d.project_title}</Link> · فتحه{" "}
          {d.opened_by_name} · {formatDateTime(d.created_at)} · المشروع جان: {PROJECT_STATUS[d.project_status_before]}
        </p>
        <p className="mt-4 whitespace-pre-wrap leading-8">{d.description}</p>
        <p className="mt-4 text-sm">الحَكَم: <strong>{d.arbiter_name}</strong> — حكمه نهائي وملزم.</p>
        {!resolved && <p className="mt-1 text-sm text-muted">الشغل على المشروع متوقف لحد الحكم.</p>}
      </Card>

      {resolved && (
        <Card className="border-brand/50">
          <h2 className="font-semibold">الحكم: {DISPUTE_OUTCOME[d.outcome]}</h2>
          <p className="mt-1 text-sm text-muted">
            ضد: {DISPUTE_AGAINST[d.against]} · {d.decided_at && formatDateTime(d.decided_at)}
          </p>
          <p className="mt-3 whitespace-pre-wrap leading-8">{d.decision}</p>
        </Card>
      )}

      <Card>
        <h2 className="font-semibold">النقاش</h2>
        {d.messages.length === 0 ? (
          <p className="mt-3 text-sm text-muted">ماكو ردود بعد.</p>
        ) : (
          <ul className="mt-4 flex flex-col gap-3">
            {d.messages.map((m) => (
              <li key={m.id} className={`rounded-lg p-3 text-sm ${m.by_arbiter ? "border border-brand/40" : "bg-bg"}`}>
                <p className="text-xs text-muted">
                  <strong className="text-text">{m.author_name}</strong>
                  {m.by_arbiter && " (الحَكَم)"} · {formatDateTime(m.created_at)}
                </p>
                <p className="mt-1 whitespace-pre-wrap leading-7">{m.body}</p>
              </li>
            ))}
          </ul>
        )}
        {!resolved && <Reply id={d.id} onDone={setD} />}
      </Card>

      {d.can_decide && <Decide d={d} onDone={setD} />}
    </div>
  );
}

function Reply({ id, onDone }: { id: string; onDone: (d: DisputeDetail) => void }) {
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="mt-4 flex flex-col gap-3"
      onSubmit={async (e) => {
        e.preventDefault();
        const form = e.currentTarget;
        setError(null);
        try {
          onDone(await disputes.message(id, String(new FormData(form).get("body"))));
          form.reset();
        } catch (err) {
          setError(err instanceof ApiError ? err.message : t.genericError);
        }
      }}
    >
      <Field label="ردك" hint="اكتب الوقائع والأدلة (روابط PR، تواريخ). ممنوع التفاوض خارج المنصة.">
        <Textarea name="body" rows={3} maxLength={4000} required />
      </Field>
      {error && <ErrorText>{error}</ErrorText>}
      <Button type="submit" variant="ghost">إرسال الرد</Button>
    </form>
  );
}

function Decide({ d, onDone }: { d: DisputeDetail; onDone: (d: DisputeDetail) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Card>
      <h2 className="font-semibold">إصدار الحكم</h2>
      <form
        className="mt-4 flex flex-col gap-4"
        onSubmit={async (e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          setBusy(true);
          setError(null);
          try {
            onDone(
              await disputes.decide(d.id, {
                outcome: String(f.get("outcome")) as DisputeOutcome,
                against: String(f.get("against")) as DisputeAgainst,
                decision: String(f.get("decision")),
              }),
            );
          } catch (err) {
            setError(err instanceof ApiError ? err.message : t.genericError);
          } finally {
            setBusy(false);
          }
        }}
      >
        <fieldset className="flex flex-col gap-2 text-sm">
          <legend className="mb-1 text-muted">شنو يصير بالمشروع؟</legend>
          {d.allowed_outcomes.map((o, i) => (
            <label key={o} className="flex items-center gap-2">
              <input type="radio" name="outcome" value={o} defaultChecked={i === 0} /> {DISPUTE_OUTCOME[o]}
            </label>
          ))}
        </fieldset>
        <fieldset className="flex flex-wrap gap-4 text-sm">
          <legend className="mb-1 text-muted">الحكم ضد منو؟ (يأثر على المستويات ودرجة المراجع)</legend>
          {(["none", "programmers", "client", "reviewer"] as const).map((a) => (
            <label key={a} className="flex items-center gap-2">
              <input type="radio" name="against" value={a} defaultChecked={a === "none"} /> {DISPUTE_AGAINST[a]}
            </label>
          ))}
        </fieldset>
        <Field label="نص الحكم وسببه">
          <Textarea name="decision" rows={4} minLength={20} maxLength={5000} required />
        </Field>
        {error && <ErrorText>{error}</ErrorText>}
        <Button type="submit" disabled={busy}>إصدار الحكم</Button>
      </form>
    </Card>
  );
}
