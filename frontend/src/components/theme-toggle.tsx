"use client";

import { Moon, Sun } from "lucide-react";
import { useEffect, useRef } from "react";
import { Button } from "@/components/ui/button";
import { THEME_KEY } from "@/lib/theme";

export function ThemeToggle() {
  const button = useRef<HTMLButtonElement>(null);
  // From now on this component's own click handler does the work; see themeInitScript.
  useEffect(() => button.current?.setAttribute("data-ready", ""), []);

  function toggle(event: React.MouseEvent) {
    if ((event.nativeEvent as { themeDone?: number }).themeDone) return;
    const dark = document.documentElement.classList.toggle("dark");
    try {
      localStorage.setItem(THEME_KEY, dark ? "dark" : "light");
    } catch {
      // Storage can be blocked; the theme still switches for this visit.
    }
  }

  // Both icons are always rendered and CSS picks one, so server and client markup match.
  return (
    <Button ref={button} data-theme-toggle="" variant="secondary" size="sm" onClick={toggle} aria-label="Switch between light and dark theme">
      <Sun className="hidden dark:block" />
      <Moon className="dark:hidden" />
      <span className="dark:hidden">Dark</span>
      <span className="hidden dark:inline">Light</span>
    </Button>
  );
}
