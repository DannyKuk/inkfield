"use client";

import { useEffect, useState } from "react";
import type { LayoutCheck } from "@/lib/api";
import { toLayout } from "@/lib/editor";
import type { Draft } from "@/lib/editor";
import type { Layout } from "@/lib/layout";

export const CHECK_DELAY_MS = 300;

export type LiveCheck =
  | { state: "missing" }
  /** `last` is the answer for an earlier draft, kept on screen meanwhile. */
  | { state: "checking"; last: LayoutCheck | null }
  | { state: "done"; check: LayoutCheck }
  | { state: "failed"; last: LayoutCheck | null };

interface Answer {
  draft: Draft;
  check: LayoutCheck | null;
  last: LayoutCheck | null;
}

/** Re-checks the rules a moment after the draft last changed; an answer to an older draft is dropped. `check` must be stable. */
export function useLiveCheck(
  draft: Draft,
  check: (layout: Layout, signal: AbortSignal) => Promise<LayoutCheck>,
): LiveCheck & { retry: () => void } {
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const layout = toLayout(draft);
    if (!layout) return;
    const control = new AbortController();
    let current = true;
    const settle = (result: LayoutCheck | null) => {
      if (current) setAnswer((before) => ({ draft, check: result, last: result ?? before?.last ?? null }));
    };
    const timer = setTimeout(() => {
      check(layout, control.signal).then(settle, () => settle(null));
    }, CHECK_DELAY_MS);
    return () => {
      current = false;
      clearTimeout(timer);
      control.abort();
    };
  }, [draft, check, attempt]);

  const retry = () => {
    setAnswer((before) => before && { ...before, draft: { ...before.draft } });
    setAttempt((n) => n + 1);
  };
  if (!toLayout(draft)) return { state: "missing", retry };
  if (answer?.draft === draft) {
    return answer.check
      ? { state: "done", check: answer.check, retry }
      : { state: "failed", last: answer.last, retry };
  }
  return { state: "checking", last: answer?.last ?? null, retry };
}
