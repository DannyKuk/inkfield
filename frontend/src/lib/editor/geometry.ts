import type { Point } from "./types";

export const GRID = 0.5;
export const JOINT = 0.4;
export const INSIDE_WALL = 0.2;
export const SLACK = 0.01;
const EPS = 1e-9;

/** True when d is within limit, the limit itself counting as in (with slack). */
export function withinIncl(d: number, limit: number): boolean {
  return d <= limit + SLACK;
}

/** True when d is under limit, the limit itself counting as out (with slack). */
export function belowExcl(d: number, limit: number): boolean {
  return d < limit - SLACK;
}

export function dist(a: Point, b: Point): number {
  return Math.hypot(a[0] - b[0], a[1] - b[1]);
}

export function same(a: Point, b: Point): boolean {
  return dist(a, b) < EPS;
}

/** Rounds to the 0.5 m grid, halves up (12.25 gives 12.5). */
export function gridRound(v: number): number {
  return Math.floor(v / GRID + 0.5 + EPS) * GRID;
}

export function segDist(p: Point, a: Point, b: Point): number {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len2 = dx * dx + dy * dy;
  if (len2 === 0) return dist(p, a);
  const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2));
  return dist(p, [a[0] + t * dx, a[1] + t * dy]);
}

const cross = (o: Point, a: Point, b: Point) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);

function onSegment(p: Point, a: Point, b: Point): boolean {
  return (
    Math.abs(cross(a, b, p)) < EPS &&
    p[0] >= Math.min(a[0], b[0]) - EPS &&
    p[0] <= Math.max(a[0], b[0]) + EPS &&
    p[1] >= Math.min(a[1], b[1]) - EPS &&
    p[1] <= Math.max(a[1], b[1]) + EPS
  );
}

/** True when segments ab and cd cross or touch anywhere, ends included. */
export function segmentsTouch(a: Point, b: Point, c: Point, d: Point): boolean {
  const sign = (v: number) => (Math.abs(v) < EPS ? 0 : v > 0 ? 1 : -1);
  const d1 = sign(cross(a, b, c));
  const d2 = sign(cross(a, b, d));
  const d3 = sign(cross(c, d, a));
  const d4 = sign(cross(c, d, b));
  if (d1 * d2 < 0 && d3 * d4 < 0) return true;
  return onSegment(c, a, b) || onSegment(d, a, b) || onSegment(a, c, d) || onSegment(b, c, d);
}

/** True when the edge s to p runs back over the edge s to q (same line, same direction). */
export function foldsBack(s: Point, q: Point, p: Point): boolean {
  const u = [q[0] - s[0], q[1] - s[1]];
  const v = [p[0] - s[0], p[1] - s[1]];
  const lu = Math.hypot(u[0], u[1]);
  const lv = Math.hypot(v[0], v[1]);
  if (lu === 0 || lv === 0) return false;
  return Math.abs(u[0] * v[1] - u[1] * v[0]) / lu / lv < 1e-9 && u[0] * v[0] + u[1] * v[1] > 0;
}

/** True when every point lies on one line (a shape with no area). */
export function allInLine(pts: readonly Point[]): boolean {
  const q = pts.find((p) => !same(p, pts[0]));
  if (!q) return true;
  const len = dist(pts[0], q);
  return pts.every((p) => Math.abs(cross(pts[0], q, p)) / len < 1e-6);
}

/** Distance from p to the polygon's outline. */
export function outlineDist(p: Point, pts: readonly Point[]): number {
  return Math.min(...pts.map((a, i) => segDist(p, a, pts[(i + 1) % pts.length])));
}

/** True when p is inside the polygon or on its edge. */
export function inPolygon(p: Point, pts: readonly Point[]): boolean {
  if (outlineDist(p, pts) < EPS) return true;
  let inside = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const [xi, yi] = pts[i];
    const [xj, yj] = pts[j];
    if (yi > p[1] !== yj > p[1] && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

/** Rounds away float noise and lands on a map edge exactly when it is that close. */
export function tidy(v: number, max: number): number {
  const r = Math.round(v * 1e9) / 1e9;
  if (Math.abs(r - max) < 1e-7) return max;
  if (Math.abs(r) < 1e-7) return 0;
  return r;
}

export function insideMap(p: Point, size: readonly [number, number]): boolean {
  return p[0] >= 0 && p[0] <= size[0] && p[1] >= 0 && p[1] <= size[1];
}
