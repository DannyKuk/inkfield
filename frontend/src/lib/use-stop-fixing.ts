"use client";

import { useEffect, useRef, useState } from "react";
import { isFixRoundQuestion, type Question } from "@/lib/api";

export interface StopFixing {
  /** Stop was clicked; the round still runs to its end. */
  requested: boolean;
  request: () => void;
  /** The next fix-round question is answered with its stop id, so its dialog stays closed. */
  hideQuestion: boolean;
}

/** There is no call to stop a round: keep the click and answer the next fix-round question with it. */
export function useStopFixing(
  question: Question | null,
  failedId: string | null,
  answer: (interruptId: string, text: string) => void,
): StopFixing {
  const [requested, setRequested] = useState(false);
  const answered = useRef<string | null>(null);
  const fixRound = question && isFixRoundQuestion(question) ? question : null;

  useEffect(() => {
    if (!requested || !fixRound || answered.current === fixRound.interrupt_id) return;
    answered.current = fixRound.interrupt_id;
    answer(fixRound.interrupt_id, fixRound.stop || "stop");
  }, [requested, fixRound, answer]);

  return {
    requested,
    request: () => setRequested(true),
    hideQuestion: requested && !!fixRound && failedId !== fixRound.interrupt_id,
  };
}
