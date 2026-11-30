import type { Cover } from "@/lib/layout";
import { gridPoint, snapPoint } from "./snap";
import { findJoint } from "./joint";
import { gridRound, inPolygon, insideMap, same, tidy } from "./geometry";
import { coverProblemReason, markerSpotReason, newCoverProblem, REASON, touchesWall } from "./rules";
import { MARKER_KEY, type Draft, type Item, type Point, type View, type WallEnd } from "./types";
import { placedMarkers } from "./draft";

export interface Preview {
  /** The map with the move applied (unchanged when the cursor is off the map). */
  layout: Draft;
  /** Why the move is refused, or null. */
  refused: string | null;
}

export const coverWith = (c: Cover, points: Point[]): Cover => ({ ...c, points: points as Cover["points"] });

function moveEnds(d: Draft, ends: readonly WallEnd[], to: (p: Point) => Point): Draft {
  const walls = d.walls.map((w, i) => {
    let next = w;
    for (const e of ends) if (e.wall === i) next = { ...next, [e.end]: to(next[e.end]) };
    return next;
  });
  return { ...d, walls };
}

/** Refusal for walls that a move changed: a wall that has just become zero-length, then one now over a marker. */
function wallsRefusal(before: Draft, after: Draft, walls: readonly number[]): string | null {
  if (walls.some((i) => same(after.walls[i].a, after.walls[i].b) && !same(before.walls[i].a, before.walls[i].b))) {
    return REASON.zeroWall;
  }
  for (const i of walls) {
    const m = placedMarkers(after).find((mk) => touchesWall(mk.p, after.walls[i]) && !touchesWall(mk.p, before.walls[i]));
    if (m) return REASON.wallOverMarker(m.name);
  }
  return null;
}

function coverMarkerRefusal(d: Draft, now: readonly Point[], before: readonly Point[]): string | null {
  const m = placedMarkers(d).find((mk) => inPolygon(mk.p, now) && !inPolygon(mk.p, before));
  return m ? REASON.coverOverMarker(m.name) : null;
}

type Shift = { step: Point } | { refused: string };

/** The 0.5 m step of a whole-shape move: refused if the move itself leaves the map, else cut to stay on it. */
function shift(d: Draft, pts: readonly Point[], delta: Point): Shift {
  const [w, h] = d.size_m;
  if (pts.some((p) => !insideMap([p[0] + delta[0], p[1] + delta[1]], d.size_m))) return { refused: REASON.outside(d) };
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const clamp = (v: number, lo: number, hi: number) => Math.min(Math.max(v, lo), hi);
  return {
    step: [
      clamp(gridRound(delta[0]), -Math.min(...xs), w - Math.max(...xs)),
      clamp(gridRound(delta[1]), -Math.min(...ys), h - Math.max(...ys)),
    ],
  };
}

const moveBy = (d: Draft, step: Point) => (p: Point): Point => [tidy(p[0] + step[0], d.size_m[0]), tidy(p[1] + step[1], d.size_m[1])];

function sameEnd(a: WallEnd, b: WallEnd) {
  return a.wall === b.wall && a.end === b.end;
}

/** The ends of both sides of a wall with everything joined to them. */
function wallAndJoints(d: Draft, wall: number): WallEnd[] {
  const all = [...findJoint(d, { wall, end: "a" }), ...findJoint(d, { wall, end: "b" })];
  return all.filter((e, i) => all.findIndex((o) => sameEnd(o, e)) === i);
}

/** The map as it looks while `item` is dragged from the press at `from` to the cursor, and whether that is refused. */
export function dragPreview(base: Draft, item: Item, from: Point, cursor: Point, view: View): Preview {
  const refuse = (reason: string, layout: Draft = base): Preview => ({ layout, refused: reason });
  const ok = (layout: Draft): Preview => ({ layout, refused: null });
  const delta: Point = [cursor[0] - from[0], cursor[1] - from[1]];
  if (!insideMap(cursor, base.size_m)) return refuse(REASON.outside(base));
  // back at the press point: the item is exactly as it was, never snapped
  if (delta[0] === 0 && delta[1] === 0) return ok(base);
  const moved = (p: Point): Point => [p[0] + delta[0], p[1] + delta[1]];

  switch (item.kind) {
    case "marker": {
      const p = gridPoint(base, moved(base.markers[MARKER_KEY[item.name]] ?? from));
      const layout = { ...base, markers: { ...base.markers, [MARKER_KEY[item.name]]: p } };
      return { layout, refused: markerSpotReason(base, item.name, p) };
    }
    case "wallEnd": {
      const joint = findJoint(base, item);
      const t = snapPoint(base, moved(base.walls[item.wall][item.end]), view, { skip: (e) => e.wall === item.wall || joint.some((j) => sameEnd(j, e)) });
      if (!insideMap(t, base.size_m)) return refuse(REASON.outside(base));
      const layout = moveEnds(base, joint, () => t);
      return { layout, refused: wallsRefusal(base, layout, joint.map((e) => e.wall)) };
    }
    case "wall": {
      const ends = wallAndJoints(base, item.wall);
      const shifted = shift(base, ends.map((e) => base.walls[e.wall][e.end]), delta);
      if ("refused" in shifted) return refuse(shifted.refused);
      if (shifted.step[0] === 0 && shifted.step[1] === 0) return ok(base);
      const layout = moveEnds(base, ends, moveBy(base, shifted.step));
      return { layout, refused: wallsRefusal(base, layout, [...new Set(ends.map((e) => e.wall))]) };
    }
    case "coverCorner": {
      const cover = base.covers[item.cover];
      const t = snapPoint(base, moved(cover.points[item.corner]), view);
      if (!insideMap(t, base.size_m)) return refuse(REASON.outside(base));
      const points = cover.points.map((p, i) => (i === item.corner ? t : p));
      const layout = { ...base, covers: base.covers.map((c, i) => (i === item.cover ? coverWith(c, points) : c)) };
      const problem = newCoverProblem(points, cover.points);
      return { layout, refused: problem ? coverProblemReason(problem) : coverMarkerRefusal(base, points, cover.points) };
    }
    case "cover": {
      const cover = base.covers[item.cover];
      const shifted = shift(base, cover.points, delta);
      if ("refused" in shifted) return refuse(shifted.refused);
      if (shifted.step[0] === 0 && shifted.step[1] === 0) return ok(base);
      const points = cover.points.map(moveBy(base, shifted.step));
      const layout = { ...base, covers: base.covers.map((c, i) => (i === item.cover ? coverWith(c, points) : c)) };
      return { layout, refused: coverMarkerRefusal(base, points, cover.points) };
    }
  }
}
