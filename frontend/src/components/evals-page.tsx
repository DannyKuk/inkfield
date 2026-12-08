"use client";

import { useEffect, useRef } from "react";
import { SiteHeader } from "@/components/site-header";

/** The eval page in its own document, so its CSS stays out of the app's; it follows the app's theme. */
export function EvalsPage({ html }: { html: string }) {
  const frame = useRef<HTMLIFrameElement>(null);

  useEffect(() => {
    const sync = () => {
      const root = frame.current?.contentDocument?.documentElement;
      if (root) root.dataset.theme = document.documentElement.classList.contains("dark") ? "dark" : "light";
    };
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    const el = frame.current;
    el?.addEventListener("load", sync);
    return () => {
      observer.disconnect();
      el?.removeEventListener("load", sync);
    };
  }, []);

  return (
    <div className="flex h-dvh flex-col">
      <SiteHeader />
      <iframe ref={frame} title="Evals" srcDoc={html} className="min-h-0 w-full flex-1 border-0" />
    </div>
  );
}
