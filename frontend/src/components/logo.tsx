// The mark follows the theme tokens, so one inline copy covers light and dark.
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={className}>
      <rect width="32" height="32" rx="7" className="fill-primary" />
      <g
        fill="none"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="stroke-primary-foreground"
      >
        <path d="M6.5 9.5 25.5 8.7 25.2 23.3 6.8 22.7Z" />
        <path d="M13.5 22.9V16.2H18.5" />
        <path d="M20.2 11.6 23 14.4M23 11.6 20.2 14.4" />
      </g>
    </svg>
  );
}

export function Logo() {
  return (
    <span className="flex items-center gap-2">
      <LogoMark className="size-6.5 shrink-0" />
      <span className="font-heading text-lg leading-none font-bold tracking-tight">Inkfield</span>
    </span>
  );
}
