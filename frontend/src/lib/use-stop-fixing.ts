"use client";

import { useEffect, useRef, useState } from "react";
import { isFixRoundQuestion, type Question } from "@/lib/api";

export interface StopFixing {
  /** Stop was clicked and not undone; the round still runs to its end. */
  requested: boolean;
  request: () => void;
  /** Undoes the click (or forgets it once the user answers the question themselves). */
  cancel: () => void;
  /** The next fix-round question is answered with its stop id, so its dialog stays closed. */
  hideQuestion: boolean;
}

const key = (runId: string) => `stop-fixing:${runId}`;

function load(runId: string): boolean {
  try {
    return sessionStorage.getItem(key(runId)) === "1";
  } catch {
    return false;
  }
}

function save(runId: string, on: boolean) {
  try {
    if (on) sessionStorage.setItem(key(runId), "1");
    else sessionStorage.removeItem(key(runId));
  } catch {
    // storage can be blocked; the click then lasts only until a reload
  }
}

/** There is no call to stop a round: keep the click and answer the next fix-round question with it. */
export function useStopFixing(
  runId: string,
  question: Question | null,
  failedId: string | null,
  /** Resolves true when the server accepted the answer. */
  answer: (interruptId: string, text: string) => Promise<boolean>,
): StopFixing {
  const [state, setState] = useState(() => ({ runId, requested: load(runId) }));
  const answered = useRef<string | null>(null);
  const fixRound = question && isFixRoundQuestion(question) ? question : null;

  // A run opened in the same component: take its own click, not the last run's.
  const requested = state.runId === runId ? state.requested : load(runId);

  useEffect(() => {
    if (!requested || !fixRound || answered.current === fixRound.interrupt_id) return;
    answered.current = fixRound.interrupt_id;
    // Forgotten only once accepted: a replayed old question is refused and the click must survive.
    void answer(fixRound.interrupt_id, fixRound.stop || "stop").then((accepted) => {
      if (accepted) save(runId, false);
    });
  }, [requested, fixRound, answer, runId]);

  const set = (on: boolean) => {
    save(runId, on);
    setState({ runId, requested: on });
  };

  return {
    requested,
    request: () => set(true),
    cancel: () => set(false),
    hideQuestion: requested && !!fixRound && failedId !== fixRound.interrupt_id,
  };
}
