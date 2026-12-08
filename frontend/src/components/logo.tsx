// Placeholder mark: rising triangle split by a vertical beam.
// Replace the path with the exact coordinates from kashad-brand-identity-final.md.
export function LogoMark({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden="true">
      <path d="M32 6 L60 58 H36 V30 H28 V58 H4 Z" fill="currentColor" />
    </svg>
  );
}

export function Logo() {
  return (
    <span className="flex items-center gap-2 text-brand">
      <LogoMark />
      <span dir="ltr" className="font-display text-xl font-semibold tracking-[0.2em]">
        KASHAD
      </span>
    </span>
  );
}
