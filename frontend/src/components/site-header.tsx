import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";

export function SiteHeader({ children }: { children?: React.ReactNode }) {
  return (
    // No rule under it: the header sits on the drafting table like the sheets do.
    <header className="flex items-center justify-between gap-3 px-4 py-2.5 sm:px-5">
      <h1>
        <Logo />
      </h1>
      <div className="flex items-center gap-2">
        <Link href="/evals" className={buttonVariants({ variant: "outline" })}>
          Evals
        </Link>
        {children}
        <ThemeToggle />
      </div>
    </header>
  );
}
