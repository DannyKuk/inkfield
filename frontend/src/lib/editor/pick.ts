import { placedMarkers } from "./draft";
import { dist, inPolygon, outlineDist, segDist, withinIncl } from "./geometry";
import { wallEnds } from "./snap";
import type { Draft, Item, Point, View } from "./types";

/** Nearest item of a group within reach; on a tie the later one (drawn last, on top). */
function nearest<T>(items: { item: T; d: number }[], reach: number): T | null {
  let best: T | null = null;
  let bestDist = Infinity;
  for (const { item, d } of items) {
    if (withinIncl(d, reach) && d <= bestDist) {
      best = item;
      bestDist = d;
    }
  }
  return best;
}

function pickMarker(d: Draft, at: Point, view: View): Item | null {
  const hit = nearest(
    placedMarkers(d).map((m) => ({ item: m.name, d: dist(at, m.p) })),
    Math.max(view.reach, view.badge ?? 0),
  );
  return hit ? { kind: "marker", name: hit } : null;
}

function pickWall(d: Draft, at: Point, view: View): Item | null {
  const hit = nearest(
    d.walls.map((w, wall) => ({ item: wall, d: segDist(at, w.a, w.b) })),
    view.reach,
  );
  return hit === null ? null : { kind: "wall", wall: hit };
}

/** What a press with the Select tool takes: marker, then wall end or cover corner, then wall line, then inside a cover. */
export function pickItem(d: Draft, at: Point, view: View): Item | null {
  const marker = pickMarker(d, at, view);
  if (marker) return marker;
  const points: { item: Item; d: number }[] = [
    ...wallEnds(d).map((e) => ({ item: { kind: "wallEnd", wall: e.wall, end: e.end } as Item, d: dist(at, e.p) })),
    ...d.covers.flatMap((c, cover) =>
      c.points.map((p, corner) => ({ item: { kind: "coverCorner", cover, corner } as Item, d: dist(at, p) })),
    ),
  ];
  const point = nearest(points, view.reach);
  if (point) return point;
  const wall = pickWall(d, at, view);
  if (wall) return wall;
  const inside = d.covers.findLastIndex((c) => inPolygon(at, c.points));
  return inside >= 0 ? { kind: "cover", cover: inside } : null;
}

/** What an Erase click removes: a marker, then a wall (end or line), then a cover (corner, edge or inside). */
export function eraseTarget(d: Draft, at: Point, view: View): Item | null {
  const marker = pickMarker(d, at, view);
  if (marker) return marker;
  const wall = pickWall(d, at, view);
  if (wall) return wall;
  const cover = nearest(
    d.covers.map((c, i) => ({ item: i, d: inPolygon(at, c.points) ? 0 : outlineDist(at, c.points) })),
    view.reach,
  );
  return cover === null ? null : { kind: "cover", cover };
}
