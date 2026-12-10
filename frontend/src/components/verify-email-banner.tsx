"use client";

import { useState } from "react";
import { ApiError, accountEmails } from "@/lib/api";

export function VerifyEmailBanner({ email }: { email: string }) {
  const [state, setState] = useState<"idle" | "sending" | "sent" | string>("idle");
  return (
    <div role="status" className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-brand/40 px-4 py-3 text-sm">
      <span>
        أكّد إيميلك <span dir="ltr">{email}</span> من الرابط اللي وصلك.
      </span>
      {state === "sent" ? (
        <span className="text-brand">انرسل رابط جديد ✓</span>
      ) : (
        <button
          type="button"
          disabled={state === "sending"}
          className="text-brand underline disabled:opacity-50"
          onClick={async () => {
            setState("sending");
            try {
              await accountEmails.resendVerification();
              setState("sent");
            } catch (err) {
              setState(err instanceof ApiError ? err.message : "صار خطأ.");
            }
          }}
        >
          {state !== "idle" && state !== "sending" ? state : "أرسل الرابط مرة ثانية"}
        </button>
      )}
    </div>
  );
}
