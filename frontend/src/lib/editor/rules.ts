import { allInLine, foldsBack, inPolygon, INSIDE_WALL, same, segDist, segmentsTouch, withinIncl } from "./geometry";
import { placedMarkers, sizeText } from "./draft";
import type { Draft, MarkerName, Point } from "./types";

type Seg = { a: Point; b: Point };

const withArticle = (n: MarkerName) => (n === "B" ? "a B" : `an ${n}`);

export const REASON = {
  second: (n: MarkerName) => `There's already ${withArticle(n)}. Use Select to move it.`,
  outside: (d: Draft) => `That's outside the map (${sizeText(d)}).`,
  zeroWall: "A wall needs two different ends.",
  onLastWall: "That wall would lie on top of the last one.",
  fewCorners: "A cover needs at least 3 corners.",
  sameSpot: "Two corners can't be in the same spot.",
  crossing: "Cover edges can't cross each other.",
  noArea: "This cover has no area: its corners are in a line.",
  markerInWall: (n: MarkerName) => `${n} can't stand inside a wall.`,
  markerInCover: (n: MarkerName) => `${n} can't stand inside a cover.`,
  wallOverMarker: (n: MarkerName) => `That would put ${n} inside a wall.`,
  coverOverMarker: (n: MarkerName) => `That would put ${n} inside a cover.`,
} as const;

export function touchesWall(p: Point, w: Seg): boolean {
  return withinIncl(segDist(p, w.a, w.b), INSIDE_WALL);
}

/** The first marker a wall would stand over, or null. */
export function markerUnderWall(d: Draft, w: Seg): MarkerName | null {
  return placedMarkers(d).find((m) => touchesWall(m.p, w))?.name ?? null;
}

/** The first marker inside a cover shape, or null. */
export function markerUnderCover(d: Draft, pts: readonly Point[]): MarkerName | null {
  return placedMarkers(d).find((m) => inPolygon(m.p, pts))?.name ?? null;
}

/** A marker spot that is inside a wall or a cover, as a reason; null when the spot is free. */
export function markerSpotReason(d: Draft, name: MarkerName, p: Point): string | null {
  if (d.walls.some((w) => touchesWall(p, w))) return REASON.markerInWall(name);
  if (d.covers.some((c) => inPolygon(p, c.points))) return REASON.markerInCover(name);
  return null;
}

export type CoverProblem = "spot" | "area" | "cross";

const problemReason: Record<CoverProblem, string> = { spot: REASON.sameSpot, area: REASON.noArea, cross: REASON.crossing };
export const coverProblemReason = (p: CoverProblem) => problemReason[p];

/** What is wrong with a closed shape, in the order the rules check it. */
export function coverProblems(pts: readonly Point[]): CoverProblem[] {
  const out: CoverProblem[] = [];
  if (pts.some((p, i) => pts.some((q, j) => i < j && same(p, q)))) out.push("spot");
  if (allInLine(pts)) out.push("area");
  if (selfCrosses(pts)) out.push("cross");
  return out;
}

function selfCrosses(pts: readonly Point[]): boolean {
  const n = pts.length;
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      const a = pts[i];
      const b = pts[(i + 1) % n];
      const c = pts[j];
      const e = pts[(j + 1) % n];
      if (j === i + 1) {
        if (foldsBack(b, a, e)) return true;
      } else if (i === 0 && j === n - 1) {
        if (foldsBack(a, b, c)) return true;
      } else if (segmentsTouch(a, b, c, e)) {
        return true;
      }
    }
  }
  return false;
}

/** The first problem a shape has now that it did not have before. */
export function newCoverProblem(now: readonly Point[], before: readonly Point[]): CoverProblem | null {
  const old = coverProblems(before);
  return coverProblems(now).find((p) => !old.includes(p)) ?? null;
}

/** True when a new edge from the last corner of an open shape to p crosses it or runs back over its last edge. */
export function edgeCrosses(open: readonly Point[], p: Point): boolean {
  const n = open.length;
  if (n < 2) return false;
  const last = open[n - 1];
  if (foldsBack(last, open[n - 2], p)) return true;
  for (let i = 0; i < n - 2; i++) if (segmentsTouch(last, p, open[i], open[i + 1])) return true;
  return false;
}
