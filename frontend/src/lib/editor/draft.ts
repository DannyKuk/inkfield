import type { Layout } from "@/lib/layout";
import { MARKER_KEY, MARKER_NAMES } from "./types";
import type { Draft, MarkerName, Point } from "./types";

export const BLANK_SIZE: [number, number] = [80, 60];

export function blankDraft(): Draft {
  return { version: 1, size_m: [...BLANK_SIZE], walls: [], covers: [], markers: {}, theme: null, outside: [] };
}

export function draftFrom(layout: Layout): Draft {
  return layout;
}

export function missingMarkers(d: Draft): MarkerName[] {
  return MARKER_NAMES.filter((n) => d.markers[MARKER_KEY[n]] === undefined);
}

/** The layout to send, or null while a marker is missing. */
export function toLayout(d: Draft): Layout | null {
  const { spawn_a, spawn_b, objective } = d.markers;
  if (!spawn_a || !spawn_b || !objective) return null;
  return { ...d, markers: { spawn_a, spawn_b, objective } };
}

export function markerAt(d: Draft, name: MarkerName): Point | undefined {
  return d.markers[MARKER_KEY[name]];
}

export function placedMarkers(d: Draft): { name: MarkerName; p: Point }[] {
  return MARKER_NAMES.flatMap((name) => {
    const p = markerAt(d, name);
    return p ? [{ name, p }] : [];
  });
}

/** Same map in size and content. */
export function sameDraft(a: Draft, b: Draft): boolean {
  return a === b || JSON.stringify(a) === JSON.stringify(b);
}

export function sizeText(d: Draft): string {
  const n = (v: number) => String(Number(v.toFixed(1)));
  return `${n(d.size_m[0])} × ${n(d.size_m[1])} m`;
}
