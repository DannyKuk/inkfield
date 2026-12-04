"use client";

import { useEffect, useState } from "react";
import { createApi, type Run } from "@/lib/api";

export type RunData = Pick<Run, "fix_rounds" | "model_mode">;

/** Whether the run uses sample or replayed data; null until known, and when the run cannot be read. */
export function useRunData(runId: string): RunData | null {
  const [data, setData] = useState<{ runId: string; data: RunData } | null>(null);
  useEffect(() => {
    let stopped = false;
    createApi()
      .getRun(runId)
      .then((run) => {
        if (!stopped) setData({ runId, data: { fix_rounds: run.fix_rounds, model_mode: run.model_mode } });
      })
      .catch(() => {});
    return () => {
      stopped = true;
    };
  }, [runId]);
  return data?.runId === runId ? data.data : null;
}
