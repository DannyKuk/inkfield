"use client";

import { useCallback, useEffect, useState } from "react";
import { createApi, type RoundFrames, type Rounds } from "@/lib/api";

type Failure = "rounds" | "frames" | null;

/** The rounds on offer for a run and the frames of the one picked; the first is picked when they arrive. */
export function useWatchRound(runId: string) {
  const [rounds, setRounds] = useState<Rounds | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [frames, setFrames] = useState<Record<string, RoundFrames>>({});
  const [failure, setFailure] = useState<Failure>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let current = true;
    createApi()
      .getRounds(runId)
      .then(
        (found) => {
          if (!current) return;
          setRounds(found);
          setPicked((was) => was ?? found.rounds[0]?.id ?? null);
          setFailure(null);
        },
        () => current && setFailure("rounds"),
      );
    return () => {
      current = false;
    };
  }, [runId, attempt]);

  const wanted = picked && !frames[picked] ? picked : null;
  useEffect(() => {
    if (!wanted) return;
    let current = true;
    createApi()
      .getRoundFrames(runId, wanted)
      .then(
        (found) => {
          if (!current) return;
          setFrames((had) => ({ ...had, [wanted]: found }));
          setFailure(null);
        },
        () => current && setFailure("frames"),
      );
    return () => {
      current = false;
    };
  }, [runId, wanted, attempt]);

  return {
    rounds,
    picked,
    pick: setPicked,
    round: picked ? (frames[picked] ?? null) : null,
    failure,
    retry: useCallback(() => {
      setFailure(null);
      setAttempt((n) => n + 1);
    }, []),
    /** No round to show yet and no failure either. */
    loading: failure === null && (!rounds || !!wanted),
    /** The playtest has no round to watch (every one of the first ones was unplayable). */
    empty: !!rounds && rounds.rounds.length === 0,
  };
}
