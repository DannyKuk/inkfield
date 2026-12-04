"use client";

import { useState } from "react";

const key = (name: string, runId: string) => `${name}-minimised:${runId}`;
const memory = new Map<string, boolean>();

function load(name: string, runId: string): boolean {
  try {
    return sessionStorage.getItem(key(name, runId)) === "1";
  } catch {
    return memory.get(key(name, runId)) ?? false;
  }
}

/** Whether a panel is shrunk to one line; kept for the run until the tab closes. */
export function useMinimised(name: string, runId: string) {
  const [state, setState] = useState<{ runId: string; on: boolean }>(() => ({ runId, on: load(name, runId) }));
  const on = state.runId === runId ? state.on : load(name, runId);
  function set(next: boolean) {
    setState({ runId, on: next });
    memory.set(key(name, runId), next);
    try {
      if (next) sessionStorage.setItem(key(name, runId), "1");
      else sessionStorage.removeItem(key(name, runId));
    } catch {
      // storage can be blocked; the in-memory copy then lasts until a reload
    }
  }
  return [on, set] as const;
}
