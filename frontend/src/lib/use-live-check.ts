"use client";

import { useEffect, useState } from "react";
import type { LayoutCheck } from "@/lib/api";
import { toLayout } from "@/lib/editor";
import type { Draft } from "@/lib/editor";
import { isBusy, tooBigText, type TooBig } from "@/lib/editor/api-problem";
import type { Layout } from "@/lib/layout";

export const CHECK_DELAY_MS = 300;
/** Waits before asking again when the server says it is busy; one ask at a time, and then it gives up. */
export const BUSY_RETRY_MS = [1000, 2000, 4000, 8000];

export type LiveCheck =
  | { state: "missing" }
  /** `last` is the answer for an earlier draft, kept on screen meanwhile. */
  | { state: "checking"; last: LayoutCheck | null }
  /** The server is busy; the check is asked again shortly. */
  | { state: "busy"; last: LayoutCheck | null }
  | { state: "done"; check: LayoutCheck }
  /** `tooBig` says which size limit the map is over (asking again cannot help); `busy`: the server stayed busy through every retry. */
  | { state: "failed"; last: LayoutCheck | null; tooBig: TooBig | null; busy: boolean };

type Problem = { kind: "busy" } | { kind: "failed"; tooBig: TooBig | null; busy: boolean };

interface Answer {
  draft: Draft;
  check: LayoutCheck | null;
  problem: Problem | null;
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
    let timer: ReturnType<typeof setTimeout> | undefined;
    const settle = (result: LayoutCheck | null, problem: Problem | null) => {
      if (current) setAnswer((before) => ({ draft, check: result, problem, last: result ?? before?.last ?? null }));
    };
    const ask = (busyAnswers: number) => {
      check(layout, control.signal).then(
        (result) => settle(result, null),
        (error) => {
          if (isBusy(error) && busyAnswers < BUSY_RETRY_MS.length) {
            settle(null, { kind: "busy" });
            timer = setTimeout(() => ask(busyAnswers + 1), BUSY_RETRY_MS[busyAnswers]);
          } else {
            settle(null, { kind: "failed", tooBig: tooBigText(error), busy: isBusy(error) });
          }
        },
      );
    };
    timer = setTimeout(() => ask(0), CHECK_DELAY_MS);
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
    if (answer.check) return { state: "done", check: answer.check, retry };
    if (answer.problem?.kind === "busy") return { state: "busy", last: answer.last, retry };
    const failed = answer.problem?.kind === "failed" ? answer.problem : null;
    return { state: "failed", last: answer.last, tooBig: failed?.tooBig ?? null, busy: !!failed?.busy, retry };
  }
  return { state: "checking", last: answer?.last ?? null, retry };
}
