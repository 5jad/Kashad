import type { Metadata } from "next";
import { Logo } from "@/components/logo";
import { Card } from "@/components/ui";
import { ResetForm } from "./reset-form";

export const metadata: Metadata = { title: "كلمة مرور جديدة", robots: { index: false } };

export default async function ResetPasswordPage({ searchParams }: PageProps<"/reset-password">) {
  const sp = await searchParams;
  const uid = typeof sp.uid === "string" ? sp.uid : "";
  const token = typeof sp.token === "string" ? sp.token : "";
  return (
    <main className="flex flex-1 items-center justify-center px-6 py-16">
      <Card className="w-full max-w-md">
        <div className="mb-8 flex flex-col items-center gap-3">
          <Logo />
          <h1 className="text-2xl font-bold">كلمة مرور جديدة</h1>
        </div>
        <ResetForm uid={uid} token={token} />
      </Card>
    </main>
  );
}
