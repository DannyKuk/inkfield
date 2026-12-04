"use client";

import { useCallback, useEffect, useState } from "react";
import { createApi, type Check, type Playtest, type RunEvent, type RunVersion } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import type { RunData } from "@/components/sample-data-marker";

interface Loaded<T> {
  runId: string;
  key: string;
  data: T | null;
  failed: boolean;
}

export interface Load<T> {
  /** The newest answer so far; kept while a newer one loads. */
  data: T | null;
  /** A request for the current key is in flight. */
  loading: boolean;
  /** The request for the current key failed. */
  failed: boolean;
  /** The server answered but has nothing yet (a run that stopped to ask a question has no layout). */
  empty: boolean;
  retry: () => void;
}

// One fetch per key; an answer to an older key is dropped, the last good answer stays.
function useLoad<T>(runId: string, enabled: boolean, key: number, fetchIt: () => Promise<T | null>): Load<T> {
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<Loaded<T> | null>(null);
  const want = `${key}.${attempt}`;

  useEffect(() => {
    if (!enabled) return;
    let current = true;
    const settle = (data: T | null, failed: boolean) => {
      if (!current) return;
      setLoaded((before) => ({
        runId,
        key: want,
        data: data ?? (before?.runId === runId ? before.data : null),
        failed,
      }));
    };
    fetchIt().then(
      (data) => settle(data, false),
      () => settle(null, true),
    );
    return () => {
      current = false;
    };
    // fetchIt changes every render; the key says when to ask again
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId, enabled, want]);

  const mine = loaded?.runId === runId ? loaded : null;
  const settled = mine?.key === want;
  return {
    data: mine?.data ?? null,
    loading: enabled && !settled,
    failed: enabled && settled && mine.failed,
    empty: enabled && settled && !mine.failed && mine.data === null,
    retry: useCallback(() => setAttempt((n) => n + 1), []),
  };
}

const finishedCount = (events: readonly RunEvent[], stages: string[]) =>
  events.filter((e) => e.event === "stage_finished" && stages.includes(e.data.stage)).length;

export interface RunResults {
  layout: Load<{ layout: Layout; versions: RunVersion[] } & RunData>;
  check: Load<Check>;
  playtest: Load<Playtest>;
}

/**
 * The run's layout and rule results, fetched when the stages that make them finish
 * (read, apply and apply_fence change the layout, a drawn map has it from the start; check and playtest make the results) and again when one runs once more.
 */
export function useRunResults(
  runId: string,
  events: readonly RunEvent[],
  baseUrl?: string,
): RunResults {
  // A drawn map is never read: its layout (version 1) is there once the check starts.
  const startedStage = (stage: string) => events.some((e) => e.event === "stage_started" && e.data.stage === stage);
  const drawn = startedStage("check") && !startedStage("read");
  const edits = events.filter((e) => e.event === "edited").length;
  const layoutKey = finishedCount(events, ["read", "apply", "apply_fence"]) + edits + (drawn ? 1 : 0);
  const checkKey = finishedCount(events, ["check"]);
  const layout = useLoad(runId, layoutKey > 0, layoutKey, async () => {
    const run = await createApi({ baseUrl }).getRun(runId);
    const { fix_rounds, model_mode } = run;
    return run.layout ? { layout: run.layout, versions: run.versions ?? [], fix_rounds, model_mode } : null;
  });
  const check = useLoad(runId, checkKey > 0, checkKey, () => createApi({ baseUrl }).getCheck(runId));
  const playtestKey = finishedCount(events, ["playtest"]);
  const playtest = useLoad(runId, playtestKey > 0, playtestKey, () =>
    createApi({ baseUrl }).getPlaytest(runId),
  );
  return { layout, check, playtest };
}

/** The map as Read found it (version 1), asked for only where it is shown. */
export function useReadLayout(runId: string, events: readonly RunEvent[], baseUrl?: string): Load<Layout> {
  const key = finishedCount(events, ["read"]);
  return useLoad(runId, key > 0, key, () => createApi({ baseUrl }).getLayoutVersion(runId, 1));
}
