"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "cn";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";

const NAV = [
  { href: "/evals", label: "Evals" },
  { href: "/usage", label: "Usage" },
];

export function SiteHeader({ children }: { children?: React.ReactNode }) {
  const pathname = usePathname();
  return (
    // No rule under it: the header sits on the drafting table like the sheets do.
    <header className="flex items-center justify-between gap-3 px-4 py-2.5 sm:px-5">
      <h1>
        <Link href="/" className="rounded-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">
          <Logo />
        </Link>
      </h1>
      <div className="flex items-center gap-2">
        {NAV.map(({ href, label }) => {
          const active = pathname === href || pathname?.startsWith(`${href}/`);
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={cn(buttonVariants({ variant: active ? "default" : "outline", size: "sm" }))}
            >
              {label}
            </Link>
          );
        })}
        {children}
        <ThemeToggle />
      </div>
    </header>
  );
}
