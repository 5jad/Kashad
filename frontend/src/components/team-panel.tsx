"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText, Field, Textarea } from "@/components/ui";
import { ApiError, projects, teams, type Backup, type Team, type TeamMember, type TeamSeat } from "@/lib/api";
import { t } from "@/lib/i18n";
import { BLOCK_REASON, LEAVE_REASON, formatDate } from "@/lib/projects";

const errorOf = (err: unknown) => (err instanceof ApiError ? err.message : t.genericError);

/** Members, their share of the done work against their seat's weight, vacant seats and backups. */
export function TeamPanel({ projectId, onChange }: { projectId: string; onChange: () => Promise<unknown> }) {
  const [team, setTeam] = useState<Team | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    teams.get(projectId).then(setTeam).catch((err) => setError(errorOf(err)));
  }, [projectId]);

  const refresh = useCallback(
    async (next?: Team) => {
      setTeam(next ?? (await teams.get(projectId)));
      await onChange();
    },
    [projectId, onChange],
  );

  if (!team) return error ? <ErrorText>{error}</ErrorText> : null;
  const supervisor = team.my_role === "reviewer" || team.my_role === "admin";
  const active = team.members.filter((m) => m.status === "active" || m.status === "completed");
  const left = team.members.filter((m) => m.status === "withdrawn" || m.status === "replaced");
  const empty = team.seats.filter((s) => s.status !== "filled");

  return (
    <Card>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-semibold">الفريق</h2>
        {team.my_role !== "client" && team.mode === "team" && (
          <p className="text-xs text-muted">
            الحصة = وزن التاسكات المنجزة لكل عضو (التاسك المشترك يتقسم بالتساوي). النقاط عند الإغلاق تمشي على هالحصة.
          </p>
        )}
      </div>

      <ul className="mt-4 flex flex-col gap-4">
        {active.map((m) => (
          <MemberRow key={m.assignment_id} m={m} team={team} supervisor={supervisor} onDone={refresh} />
        ))}
      </ul>

      {empty.map((seat) => (
        <VacantSeat key={seat.id} seat={seat} supervisor={supervisor} onDone={refresh} />
      ))}

      {left.length > 0 && team.my_role !== "client" && (
        <div className="mt-5 border-t border-line pt-4">
          <p className="text-sm text-muted">طلعوا من الفريق</p>
          <ul className="mt-2 flex flex-col gap-2 text-sm">
            {left.map((m) => (
              <LeftRow key={m.assignment_id} m={m} supervisor={supervisor} onDone={refresh} />
            ))}
          </ul>
        </div>
      )}

      {team.can_withdraw && <Withdraw projectId={projectId} />}
      <ErrorText>{error}</ErrorText>
    </Card>
  );
}

function ShareMeter({ m }: { m: TeamMember }) {
  const done = Math.round(m.share * 100);
  return (
    <div className="mt-2" title={`أنجز ${done}% من الشغل المنجز · وزن مقعده ${m.seat_weight}%`}>
      <div className="relative h-2 rounded-full bg-brand/15" role="meter" aria-label={`حصة ${m.full_name}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={done}>
        {done > 0 && <div className="h-2 rounded-full bg-brand" style={{ width: `${done}%` }} />}
        {/* The seat's weight is the target: a thin marker on the same scale. */}
        <span className="absolute -top-1 h-4 w-0.5 rounded bg-text" style={{ insetInlineStart: `calc(${m.seat_weight}% - 1px)` }} aria-hidden />
      </div>
      <p className="mt-1 text-xs text-muted">
        أنجز <span className="font-semibold text-text" dir="ltr">{done}%</span> · وزن مقعده{" "}
        <span dir="ltr">{m.seat_weight}%</span>
        {m.open_weight > 0 && <> · بيده شغل بوزن {m.open_weight}</>}
      </p>
    </div>
  );
}

function MemberRow({ m, team, supervisor, onDone }: { m: TeamMember; team: Team; supervisor: boolean; onDone: (t?: Team) => Promise<void> }) {
  const [removing, setRemoving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const showShare = team.my_role !== "client" && team.mode === "team";
  return (
    <li>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{m.full_name}</span>
        <span className="text-sm text-muted">· {m.role_title}</span>
        {m.is_lead && !m.role_title.includes("قائد") && <Badge>قائد الفريق</Badge>}
        {m.is_backup && <Badge tone="muted">احتياط · من {formatDate(m.joined_at)}</Badge>}
        {supervisor && m.imbalanced && <Badge tone="danger">بعيد عن وزن مقعده</Badge>}
        {supervisor && m.status === "active" && !removing && (
          <button type="button" className="ms-auto text-xs text-muted hover:text-danger" onClick={() => setRemoving(true)}>
            إبعاد من المقعد
          </button>
        )}
      </div>
      {showShare && <ShareMeter m={m} />}
      {removing && (
        <form
          className="mt-3 flex flex-col gap-3 rounded-lg border border-line p-3"
          onSubmit={async (e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            setError(null);
            try {
              await onDone(await teams.remove(m.assignment_id, f.get("reason") as "inactive" | "removed", String(f.get("note"))));
              setRemoving(false);
            } catch (err) {
              setError(errorOf(err));
            }
          }}
        >
          <Field label="السبب">
            <select name="reason" defaultValue="inactive" className="rounded-lg border border-line bg-bg px-3 py-2">
              <option value="inactive">انقطع عن الشغل (خصم 50 نقطة وانتظار 30 يوم)</option>
              <option value="removed">إعادة توزيع الفريق (بدون عقوبة)</option>
            </select>
          </Field>
          <Field label="التفاصيل" hint="توصل للمبرمج وتنحفظ بالسجل.">
            <Textarea name="note" rows={2} required minLength={10} maxLength={1000} />
          </Field>
          <p className="text-xs text-muted">تاسكاته غير المنجزة ترجع للوحة، والشغل المنجز يبقى محسوب إله، ويتسحب وصوله للريبو.</p>
          <div className="flex items-center gap-2">
            <Button type="submit" variant="ghost" className="px-3 py-1.5 text-sm">تأكيد الإبعاد</Button>
            <Button type="button" variant="ghost" className="px-3 py-1.5 text-sm" onClick={() => setRemoving(false)}>{t.cancel}</Button>
          </div>
          <ErrorText>{error}</ErrorText>
        </form>
      )}
    </li>
  );
}

function LeftRow({ m, supervisor, onDone }: { m: TeamMember; supervisor: boolean; onDone: (t?: Team) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <li>
      <span>{m.full_name}</span>
      <span className="text-muted"> · {m.role_title} · {LEAVE_REASON[m.leave_reason] ?? m.leave_reason}</span>
      {m.done_weight > 0 && <span className="text-muted"> · شغله المنجز يبقى محسوب ({Math.round(m.share * 100)}%)</span>}
      {supervisor && m.leave_reason === "withdrew" && !open && (
        <button type="button" className="ms-2 text-xs text-brand hover:underline" onClick={() => setOpen(true)}>قبول العذر</button>
      )}
      {open && m.leave_reason === "withdrew" && (
        <form
          className="mt-2 flex flex-wrap items-end gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            setError(null);
            try {
              await onDone(await teams.excuse(m.assignment_id, String(new FormData(e.currentTarget).get("note"))));
              setOpen(false);
            } catch (err) {
              setError(errorOf(err));
            }
          }}
        >
          <Field label="ليش العذر مقبول؟" hint="ترجع النقاط المخصومة وتنشال فترة الانتظار.">
            <Textarea name="note" rows={2} required minLength={10} maxLength={1000} />
          </Field>
          <Button type="submit" variant="ghost" className="px-3 py-1.5 text-sm">قبول</Button>
          <ErrorText>{error}</ErrorText>
        </form>
      )}
    </li>
  );
}

function VacantSeat({ seat, supervisor, onDone }: { seat: TeamSeat; supervisor: boolean; onDone: (t?: Team) => Promise<void> }) {
  const [list, setList] = useState<Backup[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setError(null);
    try {
      setList(await teams.backups(seat.id));
    } catch (err) {
      setError(errorOf(err));
    }
  }

  return (
    <div className="mt-5 rounded-lg border border-dashed border-danger/50 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="danger">{seat.status === "open" ? "مفتوح للتقديم" : "مقعد شاغر"}</Badge>
        <span className="font-medium">{seat.role_title}</span>
        <span className="text-sm text-muted">· وزن {seat.weight_percent}%</span>
      </div>
      {!supervisor && <p className="mt-2 text-sm text-muted">المشرف يختار احتياط للمقعد. لحد ذاك، تاسكاته المفتوحة على اللوحة لأي واحد ياخذها.</p>}
      {supervisor && (
        <>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button variant="ghost" className="px-3 py-1.5 text-sm" onClick={load}>{list ? "تحديث الاحتياط" : "عرض الاحتياط"}</Button>
            {seat.status === "vacant" && (
              <Button
                variant="ghost"
                className="px-3 py-1.5 text-sm"
                onClick={async () => {
                  setError(null);
                  try {
                    await teams.reopen(seat.id);
                    await onDone();
                  } catch (err) {
                    setError(errorOf(err));
                  }
                }}
              >
                فتح المقعد للتقديم
              </Button>
            )}
          </div>
          {list && list.length === 0 && (
            <p className="mt-3 text-sm text-muted">ماكو احتياط. افتح المقعد للتقديم حتى يظهر المشروع بالتصفح ويقدّم عليه مبرمجين جدد.</p>
          )}
          {list && list.length > 0 && (
            <ul className="mt-3 flex flex-col gap-2 text-sm">
              {list.map((b) => (
                <li key={b.application_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line px-3 py-2">
                  <span>
                    <Link href={`/p/${b.slug}`} className="hover:text-brand">{b.full_name}</Link>
                    <span className="text-muted"> · {t.levels[b.level] ?? b.level} · {b.source === "runner_up" ? "من الجولة الأولى" : "تقديم جديد"}</span>
                    <span className="text-muted"> · الدرجة <span dir="ltr">{Math.round(b.score * 100)}</span></span>
                    {b.blocked.length > 0 && <span className="block text-xs text-danger">{b.blocked.map((r) => BLOCK_REASON[r] ?? r).join(" ")}</span>}
                  </span>
                  <Button
                    className="px-3 py-1.5 text-sm"
                    disabled={b.blocked.length > 0}
                    onClick={async () => {
                      setError(null);
                      try {
                        await projects.select(b.application_id);
                        await onDone();
                      } catch (err) {
                        setError(errorOf(err));
                      }
                    }}
                  >
                    اختياره احتياط
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <ErrorText>{error}</ErrorText>
    </div>
  );
}

function Withdraw({ projectId }: { projectId: string }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!open) {
    return (
      <button type="button" className="mt-5 text-xs text-muted hover:text-danger" onClick={() => setOpen(true)}>
        انسحاب من المشروع
      </button>
    );
  }
  return (
    <form
      className="mt-5 flex flex-col gap-3 border-t border-line pt-4"
      onSubmit={async (e) => {
        e.preventDefault();
        setError(null);
        try {
          await teams.withdraw(projectId, String(new FormData(e.currentTarget).get("note")));
          router.push("/me/progress");
        } catch (err) {
          setError(errorOf(err));
        }
      }}
    >
      <p className="text-sm leading-7">
        الانسحاب ينخصم عليه <strong>30 نقطة</strong> وتنتظر <strong>7 أيام</strong> قبل مشروع جديد، إلا إذا قبل المشرف عذرك.
        تاسكاتك غير المنجزة ترجع للفريق، وشغلك المنجز يبقى محسوب إلك.
      </p>
      <Field label="السبب">
        <Textarea name="note" rows={2} required minLength={10} maxLength={1000} />
      </Field>
      <div className="flex items-center gap-2">
        <Button type="submit" variant="ghost" className="px-3 py-1.5 text-sm text-danger">تأكيد الانسحاب</Button>
        <Button type="button" variant="ghost" className="px-3 py-1.5 text-sm" onClick={() => setOpen(false)}>{t.cancel}</Button>
      </div>
      <ErrorText>{error}</ErrorText>
    </form>
  );
}
