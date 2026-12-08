"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText, Field, Input } from "@/components/ui";
import { ApiError, orgs, type Organization } from "@/lib/api";
import { t } from "@/lib/i18n";

export function OrgList() {
  const [list, setList] = useState<Organization[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = () => orgs.mine().then(setList);

  useEffect(() => {
    void load();
  }, []);

  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    setError(null);
    try {
      const website = String(f.get("website") ?? "").trim();
      await orgs.create({
        kind: "company",
        name: String(f.get("name")),
        sector: String(f.get("sector")),
        city: String(f.get("city")),
        ...(website ? { website } : {}),
      });
      form.reset();
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t.genericError);
    }
  }

  if (!list) return <p className="text-muted">{t.loading}</p>;
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold">منظماتي</h1>
      <div className="grid gap-3">
        {list.map((o) => (
          <Link key={o.id} href={`/org/${o.id}`} className="glass flex items-center justify-between rounded-xl px-5 py-4 hover:border-brand">
            <span className="font-semibold">{o.name}</span>
            <span className="flex gap-2">
              <Badge tone="muted">{o.kind === "company" ? "شركة" : "حساب فردي"}</Badge>
              {o.verified ? <Badge>موثّقة</Badge> : <Badge tone="muted">غير موثّقة</Badge>}
            </span>
          </Link>
        ))}
      </div>
      <Card>
        <h2 className="font-semibold">إضافة شركة</h2>
        <p className="mt-2 text-sm text-muted">الإدارة توثّق الشركة بعد التأكد منها. التوثيق يزيد ثقة المبرمجين بمشاريعك.</p>
        <form onSubmit={create} className="mt-5 grid gap-4 md:grid-cols-2">
          <Field label="اسم الشركة"><Input name="name" required minLength={2} maxLength={150} /></Field>
          <Field label="القطاع"><Input name="sector" maxLength={100} placeholder="مثلاً: تقنية، صحة، تعليم" /></Field>
          <Field label="المدينة"><Input name="city" maxLength={100} /></Field>
          <Field label="الموقع الإلكتروني"><Input name="website" type="url" dir="ltr" placeholder="https://" /></Field>
          <div className="flex items-center gap-4 md:col-span-2">
            <Button type="submit">إضافة</Button>
            <ErrorText>{error}</ErrorText>
          </div>
        </form>
      </Card>
    </div>
  );
}
