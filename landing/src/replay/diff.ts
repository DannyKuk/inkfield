// What a fix changed between two saved maps: the markers it moved and the pieces it added.
import type { Layout, Point } from "./data.ts";

export type MarkerKey = keyof Layout["markers"];

export interface Change {
  moved: { key: MarkerKey; from: Point; to: Point }[];
  addedCovers: Layout["covers"];
  addedWalls: Layout["walls"];
}

// Anything under a centimetre is rounding, not a change.
const pointKey = ([x, y]: readonly number[]) => `${x.toFixed(2)},${y.toFixed(2)}`;
const coverKey = (c: Layout["covers"][number]) => `${c.height}:${c.points.map(pointKey).sort().join("|")}`;
const wallKey = (w: Layout["walls"][number]) => [pointKey(w.a), pointKey(w.b)].sort().join("|");

export function diffLayouts(before: Layout, after: Layout): Change {
  const keys: MarkerKey[] = ["spawn_a", "spawn_b", "objective"];
  const covers = new Set(before.covers.map(coverKey));
  const walls = new Set(before.walls.map(wallKey));
  return {
    moved: keys
      .filter((key) => pointKey(before.markers[key]) !== pointKey(after.markers[key]))
      .map((key) => ({ key, from: before.markers[key], to: after.markers[key] })),
    addedCovers: after.covers.filter((c) => !covers.has(coverKey(c))),
    addedWalls: after.walls.filter((w) => !walls.has(wallKey(w))),
  };
}
