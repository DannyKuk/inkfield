"use client";

import { useState } from "react";

const key = (runId: string) => `stage-details-minimised:${runId}`;

function load(runId: string): boolean {
  try {
    return sessionStorage.getItem(key(runId)) === "1";
  } catch {
    return false;
  }
}

/** Whether the step details are shrunk to their title row; kept for the run until the tab closes. */
export function useDetailsMinimised(runId: string) {
  const [state, setState] = useState<{ runId: string; on: boolean }>(() => ({ runId, on: load(runId) }));
  const on = state.runId === runId ? state.on : load(runId);
  function set(next: boolean) {
    setState({ runId, on: next });
    try {
      if (next) sessionStorage.setItem(key(runId), "1");
      else sessionStorage.removeItem(key(runId));
    } catch {
      // storage can be blocked; the choice then lasts only until a reload
    }
  }
  return [on, set] as const;
}
