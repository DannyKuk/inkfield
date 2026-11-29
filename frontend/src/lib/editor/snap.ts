import { dist, gridRound, withinIncl } from "./geometry";
import type { Draft, Point, View, WallEnd } from "./types";

export interface EndAt extends WallEnd {
  p: Point;
}

export function wallEnds(d: Draft): EndAt[] {
  return d.walls.flatMap((w, wall) => [
    { wall, end: "a" as const, p: w.a },
    { wall, end: "b" as const, p: w.b },
  ]);
}

/** Grid point of the cursor, held inside the map. */
export function gridPoint(d: Draft, cursor: Point): Point {
  const [w, h] = d.size_m;
  return [Math.min(Math.max(gridRound(cursor[0]), 0), w), Math.min(Math.max(gridRound(cursor[1]), 0), h)];
}

export interface SnapOptions {
  /** First corner of the cover being drawn: it wins over wall ends. */
  first?: Point;
  /** Wall ends that must not attract (the ends being dragged). */
  skip?: (e: WallEnd) => boolean;
}

/** Where a click lands: the first corner, else the nearest wall end in reach, else the grid. */
export function snapPoint(d: Draft, cursor: Point, view: View, opts: SnapOptions = {}): Point {
  if (opts.first && withinIncl(dist(cursor, opts.first), view.reach)) return opts.first;
  let best: EndAt | null = null;
  let bestDist = Infinity;
  for (const e of wallEnds(d)) {
    if (opts.skip?.(e)) continue;
    const dd = dist(cursor, e.p);
    if (withinIncl(dd, view.reach) && dd <= bestDist) {
      best = e;
      bestDist = dd;
    }
  }
  return best ? best.p : gridPoint(d, cursor);
}
