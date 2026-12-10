import type { Metadata } from "next";
import Link from "next/link";
import { Logo } from "@/components/logo";
import { Card } from "@/components/ui";
import { VerifyEmail } from "./verify-email";

export const metadata: Metadata = { title: "تأكيد الإيميل", robots: { index: false } };

export default async function VerifyEmailPage({ searchParams }: PageProps<"/verify-email">) {
  const token = (await searchParams).token;
  return (
    <main className="flex flex-1 items-center justify-center px-6 py-16">
      <Card className="w-full max-w-md text-center">
        <Link href="/" className="mb-6 inline-block"><Logo /></Link>
        <VerifyEmail token={typeof token === "string" ? token : ""} />
      </Card>
    </main>
  );
}
