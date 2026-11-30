import { belowExcl, dist, JOINT } from "./geometry";
import { wallEnds } from "./snap";
import type { Draft, WallEnd } from "./types";

/** The grabbed wall end plus every end linked to it by steps under 0.4 m, at most one end per wall. */
export function findJoint(d: Draft, start: WallEnd): WallEnd[] {
  const all = wallEnds(d);
  const begin = all.find((e) => e.wall === start.wall && e.end === start.end);
  if (!begin) return [];
  const joint = [begin];
  const walls = new Set([begin.wall]);
  for (let i = 0; i < joint.length; i++) {
    const cur = joint[i];
    const near = all
      .filter((e) => !walls.has(e.wall) && belowExcl(dist(cur.p, e.p), JOINT))
      .sort((x, y) => dist(cur.p, x.p) - dist(cur.p, y.p));
    for (const e of near) {
      if (walls.has(e.wall)) continue;
      walls.add(e.wall);
      joint.push(e);
    }
  }
  return joint.map(({ wall, end }) => ({ wall, end }));
}
