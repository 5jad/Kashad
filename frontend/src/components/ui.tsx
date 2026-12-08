import Link from "next/link";
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, TextareaHTMLAttributes } from "react";

export function Button({
  variant = "primary",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "danger" }) {
  const styles = {
    primary: "bg-brand text-bg hover:brightness-110",
    ghost: "border border-line text-text hover:border-brand hover:text-brand",
    danger: "border border-danger/40 text-danger hover:bg-danger/10",
  }[variant];
  return (
    <button
      className={`rounded-lg px-5 py-2.5 font-semibold transition disabled:opacity-50 ${styles} ${className}`}
      {...props}
    />
  );
}

export function ButtonLink({ href, children, variant = "primary" }: {
  href: string;
  children: ReactNode;
  variant?: "primary" | "ghost";
}) {
  const styles = variant === "primary"
    ? "bg-brand text-bg hover:brightness-110"
    : "border border-line hover:border-brand hover:text-brand";
  return (
    <Link href={href} className={`inline-block rounded-lg px-5 py-2.5 font-semibold transition ${styles}`}>
      {children}
    </Link>
  );
}

export function Field({ label, hint, error, children }: {
  label: string;
  hint?: string;
  error?: string;
  children: ReactNode;
}) {
  return (
    <label className="flex flex-col gap-1.5 text-sm">
      <span className="text-muted">{label}</span>
      {children}
      {error ? <span className="text-danger">{error}</span> : hint ? <span className="text-muted/70">{hint}</span> : null}
    </label>
  );
}

const inputCls =
  "rounded-lg border border-line bg-bg px-3 py-2.5 text-text outline-none transition focus:border-brand";

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={inputCls} {...props} />;
}

export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={`${inputCls} min-h-32 leading-7`} {...props} />;
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`glass rounded-2xl p-6 md:p-8 ${className}`}>{children}</div>;
}

export function Badge({ children, tone = "brand" }: { children: ReactNode; tone?: "brand" | "muted" | "danger" }) {
  const styles = {
    brand: "border-brand/40 text-brand",
    muted: "border-line text-muted",
    danger: "border-danger/40 text-danger",
  }[tone];
  return <span className={`inline-block rounded-full border px-3 py-1 text-xs ${styles}`}>{children}</span>;
}

export function ErrorText({ children }: { children: ReactNode }) {
  return children ? <p role="alert" className="text-sm text-danger">{children}</p> : null;
}
