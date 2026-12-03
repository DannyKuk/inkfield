"use client";

import { useEffect, useState } from "react";
import { LIGHT_INK, readInkPalette, type InkPalette } from "@/lib/ink-model";

/** The page's ink colours, read again when the light/dark class on the page changes. */
export function useInkPalette(): InkPalette {
  const [palette, setPalette] = useState(() => (typeof document === "undefined" ? LIGHT_INK : readInkPalette()));
  useEffect(() => {
    const observer = new MutationObserver(() =>
      setPalette((was) => {
        const now = readInkPalette();
        return JSON.stringify(now) === JSON.stringify(was) ? was : now;
      }),
    );
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, []);
  return palette;
}
