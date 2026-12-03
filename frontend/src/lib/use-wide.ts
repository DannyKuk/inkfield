"use client";

import { useSyncExternalStore } from "react";

const WIDE = "(min-width: 68.75rem)"; // the shell's wide breakpoint: sheets float over the model from here

function subscribe(onChange: () => void) {
  const query = window.matchMedia?.(WIDE);
  query?.addEventListener("change", onChange);
  return () => query?.removeEventListener("change", onChange);
}

/** Whether the window is wide enough for the Plan and Rules sheet to float over the model. */
export function useWide(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => window.matchMedia?.(WIDE).matches ?? true,
    () => true,
  );
}
