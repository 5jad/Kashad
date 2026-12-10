"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useMe } from "@/components/app-shell";
import { Badge, Button, Card, ErrorText, Field, Input, Textarea } from "@/components/ui";
import { ApiError, orgs, type Member, type Organization } from "@/lib/api";
import { t } from "@/lib/i18n";

export function OrgDetail({ id }: { id: string }) {
  const router = useRouter();
  const { me } = useMe();
  const [org, setOrg] = useState<Organization | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [memberError, setMemberError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    Promise.all([orgs.get(id), orgs.members(id)])
      .then(([o, m]) => {
        setOrg(o);
        setMembers(m);
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 404) router.replace("/org");
      });
  }, [id, router]);

  if (!org) return <p className="text-muted">{t.loading}</p>;
  const isOwner = org.my_role === "owner";

  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setError(null);
    setSaved(false);
    try {
      const website = String(f.get("website") ?? "").trim();
      setOrg(await orgs.update(id, {
        kind: f.get("kind") === "company" ? "company" : "individual",
        name: String(f.get("name")),
        sector: String(f.get("sector")),
        city: String(f.get("city")),
        github_account: String(f.get("github_account")).trim(),
        description: String(f.get("description")),
        ...(website ? { website } : {}),
      }));
      setSaved(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  async function addMember(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    setMemberError(null);
    try {
      await orgs.addMember(id, String(new FormData(form).get("email")));
      form.reset();
      setMembers(await orgs.members(id));
    } catch (err) {
      setMemberError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  async function remove(userId: string) {
    setMemberError(null);
    try {
      await orgs.removeMember(id, userId);
      if (userId === me.id) router.replace("/org");
      else setMembers(await orgs.members(id));
    } catch (err) {
      setMemberError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold">{org.name}</h1>
        {org.verified ? <Badge>موثّقة</Badge> : <Badge tone="muted">غير موثّقة</Badge>}
      </div>

      <Card>
        <form onSubmit={save} className="grid gap-4 md:grid-cols-2">
          <fieldset disabled={!isOwner} className="contents">
            <Field label="النوع">
              <select name="kind" defaultValue={org.kind} className="rounded-lg border border-line bg-bg px-3 py-2.5">
                <option value="individual">حساب فردي</option>
                <option value="company">شركة</option>
              </select>
            </Field>
            <Field label="الاسم" hint={org.verified ? "تغيير الاسم أو النوع يلغي التوثيق." : undefined}>
              <Input name="name" defaultValue={org.name} required minLength={2} maxLength={150} />
            </Field>
            <Field label="القطاع"><Input name="sector" defaultValue={org.sector} maxLength={100} /></Field>
            <Field label="المدينة"><Input name="city" defaultValue={org.city} maxLength={100} /></Field>
            <Field label="حساب GitHub (اختياري)" hint="بعد انتهاء الضمان ننقل ملكية الريبو لهذا الحساب أو المنظمة.">
              <Input name="github_account" defaultValue={org.github_account} maxLength={39} dir="ltr" pattern="[A-Za-z0-9-]*" placeholder="clinic-co" />
            </Field>
            <Field label="الموقع الإلكتروني"><Input name="website" type="url" dir="ltr" defaultValue={org.website} /></Field>
            <div className="md:col-span-2">
              <Field label="نبذة"><Textarea name="description" defaultValue={org.description} maxLength={2000} /></Field>
            </div>
          </fieldset>
          {isOwner && (
            <div className="flex items-center gap-4 md:col-span-2">
              <Button type="submit">{t.save}</Button>
              {saved && <span className="text-sm text-brand">{t.saved}</span>}
              <ErrorText>{error}</ErrorText>
            </div>
          )}
        </form>
      </Card>

      {org.kind === "company" && (
        <Card>
          <h2 className="font-semibold">الأعضاء</h2>
          <ul className="mt-4 flex flex-col gap-2">
            {members.map((m) => (
              <li key={m.user_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line px-4 py-3">
                <span>{m.full_name} <span dir="ltr" className="text-xs text-muted">{m.email}</span></span>
                <span className="flex items-center gap-2">
                  <Badge tone="muted">{m.role === "owner" ? "مالك" : "عضو"}</Badge>
                  {(isOwner || m.user_id === me.id) && (
                    <Button variant="danger" className="px-3 py-1 text-xs" onClick={() => remove(m.user_id)}>
                      {m.user_id === me.id ? "مغادرة" : "إزالة"}
                    </Button>
                  )}
                </span>
              </li>
            ))}
          </ul>
          {isOwner && (
            <form onSubmit={addMember} className="mt-5 flex flex-wrap items-end gap-3">
              <div className="min-w-64 flex-1">
                <Field label="إضافة عضو بالإيميل (لازم يكون مسجل)"><Input name="email" type="email" dir="ltr" required /></Field>
              </div>
              <Button type="submit" variant="ghost">إضافة</Button>
            </form>
          )}
          <div className="mt-3"><ErrorText>{memberError}</ErrorText></div>
        </Card>
      )}
    </div>
  );
}
