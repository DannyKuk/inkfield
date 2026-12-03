"use client";

import { useEffect, useState } from "react";
import { createApi, type LayoutCheck } from "@/lib/api";
import type { Layout } from "@/lib/layout";

type Barriers = NonNullable<LayoutCheck["barriers"]>;

/** Waits before asking, so a pointer sweeping over the cards asks only about the one it rests on. */
export const PREVIEW_DELAY_MS = 120;

/**
 * The barriers the ink model draws: the previewed After layout's own (from a rule check, no run, no cost),
 * kept per layout; Now's meanwhile, and when the check fails.
 */
export function usePreviewBarriers(after: Layout | null, now: Barriers | null): Barriers | null {
  const [known, setKnown] = useState<ReadonlyMap<Layout, Barriers>>(() => new Map());

  useEffect(() => {
    if (!after || known.has(after)) return;
    const control = new AbortController();
    const timer = setTimeout(() => {
      createApi()
        .checkLayout(after, control.signal)
        .then(
          (check) => setKnown((before) => new Map(before).set(after, check.barriers ?? [])),
          () => {},
        );
    }, PREVIEW_DELAY_MS);
    return () => {
      clearTimeout(timer);
      control.abort();
    };
  }, [after, known]);

  return (after && known.get(after)) || now;
}
