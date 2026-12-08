import Link from "next/link";
import { homeLabel } from "@/lib/demo";
import { SiteHeader } from "@/components/site-header";
import { buttonVariants } from "@/components/ui/button";

// An empty map sheet with a pencilled question mark.
function EmptySheet() {
  return (
    <svg viewBox="0 0 160 112" aria-hidden className="h-28 w-40 border border-foreground bg-card bg-graph bg-[length:1.25rem_1.25rem] shadow-sheet">
      <rect x="14" y="14" width="132" height="84" fill="none" stroke="var(--foreground)" strokeWidth="2" strokeDasharray="7 5" />
      <path
        d="M68 46c0-8 6-12 13-12s13 4 13 11c0 6-5 8-9 11-3 2-4 4-4 8"
        fill="none"
        stroke="var(--primary)"
        strokeWidth="3.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="81" cy="80" r="2.6" fill="var(--primary)" />
    </svg>
  );
}

/** Shown for any address the app has no page for, and for a run the server doesn't know. */
export function NotFoundPage() {
  return (
    <div className="flex min-h-screen flex-col bg-graph">
      <SiteHeader />
      <main className="mx-auto flex w-full max-w-md flex-1 flex-col items-center justify-center px-4 pb-16 text-center">
        <div className="flex flex-col items-center gap-5 border border-foreground bg-card p-8 shadow-sheet">
          <EmptySheet />
          <h2 className="font-heading text-2xl font-bold tracking-tight">This page doesn&apos;t exist</h2>
          <p className="text-muted-foreground">The address may have a typo, or the run is gone.</p>
          <Link href="/" className={buttonVariants({ variant: "default" })}>
            {homeLabel()}
          </Link>
        </div>
      </main>
    </div>
  );
}
