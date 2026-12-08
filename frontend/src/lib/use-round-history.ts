"use client";

import { useEffect, useMemo, useState } from "react";
import { createApi, type RunEvent, type RunStage, type RunVersion } from "@/lib/api";
import { roundHistory, type RoundEntry } from "@/lib/round-history";

interface Fetched {
  runId: string;
  stages: RunStage[];
  versions: RunVersion[];
}

export interface RoundHistory {
  entries: RoundEntry[];
  /** The stage log has been read at least once. */
  loaded: boolean;
  failed: boolean;
  retry: () => void;
}

const ANSWER_STAGES = ["approve", "apply", "ask_suggestions", "openings", "approve_fence", "apply_fence", "scene"];

/** The answered fix rounds of a run, read from its stage log again each time an answer has taken effect. */
export function useRoundHistory(runId: string, events: readonly RunEvent[], baseUrl?: string): RoundHistory {
  const key = events.filter((e) => e.event === "stage_finished" && ANSWER_STAGES.includes(e.data.stage)).length;
  const [fetched, setFetched] = useState<Fetched | null>(null);
  const [failedKey, setFailedKey] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const want = `${runId}.${key}.${attempt}`;

  useEffect(() => {
    if (key === 0) return;
    let current = true;
    createApi({ baseUrl })
      .getRun(runId)
      .then(
        (run) => {
          if (!current) return;
          setFetched({ runId, stages: run.stages ?? [], versions: run.versions ?? [] });
          setFailedKey(null);
        },
        () => current && setFailedKey(want),
      );
    return () => {
      current = false;
    };
  }, [runId, key, want, baseUrl]);

  const mine = fetched?.runId === runId ? fetched : null;
  const entries = useMemo(
    () => (mine ? roundHistory(events, mine.stages, mine.versions) : []),
    [events, mine],
  );
  return { entries, loaded: !!mine, failed: failedKey === want, retry: () => setAttempt((n) => n + 1) };
}
