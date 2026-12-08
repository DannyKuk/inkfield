import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { isDemo } from "@/lib/demo";
import { cn } from "@/lib/utils";

export function SiteHeader({ children }: { children?: React.ReactNode }) {
  return (
    // No rule under it: the header sits on the drafting table like the sheets do.
    <header className="flex items-center justify-between gap-3 px-4 py-2.5 sm:px-5">
      <h1>
        <Link href="/" className="rounded-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">
          <Logo />
        </Link>
      </h1>
      <div className="flex items-center gap-2">
        {isDemo() && (
          // The one demo mark, the size of the buttons next to it; not a button.
          <span className={cn(buttonVariants({ variant: "secondary", size: "sm" }), "pointer-events-none")}>Demo</span>
        )}
        <Link href="/evals" className={buttonVariants({ variant: "outline", size: "sm" })}>
          Evals
        </Link>
        {children}
        <ThemeToggle />
      </div>
    </header>
  );
}
