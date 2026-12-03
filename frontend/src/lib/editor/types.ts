import type { Point } from "@/lib/api";
import type { Layout, Markers } from "@/lib/layout";

export type { Point };

/** A layout being edited: markers may be missing (blank map, or one erased). */
export type Draft = Omit<Layout, "markers"> & { markers: Partial<Markers> };

export type MarkerName = "A" | "B" | "X";
export const MARKER_NAMES: readonly MarkerName[] = ["A", "B", "X"];
export const MARKER_KEY: Record<MarkerName, keyof Markers> = { A: "spawn_a", B: "spawn_b", X: "objective" };

export type Tool = "select" | "wall" | "cover" | "A" | "B" | "X" | "erase";

/** Full: a wall or a full cover. Low: a fence line or a low cover. */
export type Height = "full" | "low";

/** The tools that have the Full / Low choice. */
export type HeightTool = "wall" | "cover";
export const HEIGHT_TOOLS: readonly HeightTool[] = ["wall", "cover"];

export type WallEnd = { wall: number; end: "a" | "b" };

/** Something on the map that can be selected, dragged or erased. */
export type Item =
  | { kind: "marker"; name: MarkerName }
  | { kind: "wallEnd"; wall: number; end: "a" | "b" }
  | { kind: "wall"; wall: number }
  | { kind: "coverCorner"; cover: number; corner: number }
  | { kind: "cover"; cover: number };

/** Sizes in metres at the current zoom; `badge` is the marker badge radius (defaults to reach). */
export interface View {
  reach: number;
  badge?: number;
}

export const REACH_PX = 10;

/** Reach in metres for a zoom of `pxPerMetre`. */
export function reachFor(pxPerMetre: number): number {
  return REACH_PX / pxPerMetre;
}
