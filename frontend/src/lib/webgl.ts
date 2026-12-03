"use client";

import { useSyncExternalStore } from "react";

let known: boolean | null = null;

/** Whether this browser can start WebGL; asked once and remembered. */
export function hasWebgl(): boolean {
  if (known !== null) return known;
  try {
    const canvas = document.createElement("canvas");
    const gl = canvas.getContext("webgl2") ?? canvas.getContext("webgl");
    known = !!gl;
    // Free the test context so it doesn't count against the browser's limit.
    (gl as WebGLRenderingContext | null)?.getExtension("WEBGL_lose_context")?.loseContext();
  } catch {
    known = false;
  }
  return known;
}

const never = () => () => {};

/** WebGL support on the client; true on the server, so the first paint expects the model. */
export function useWebgl(): boolean {
  return useSyncExternalStore(never, hasWebgl, () => true);
}
