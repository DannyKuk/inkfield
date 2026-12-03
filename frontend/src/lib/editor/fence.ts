import { dist } from "./geometry";
import type { Point } from "./types";

/** Just under half a wall's thickness, as the fences the fix rounds add. */
export const FENCE_HALF_M = 0.199;

const round3 = (v: number) => Math.round(v * 1000) / 1000;

/**
 * The 4 corners of a fence along a to b, one wall thick, held inside the map (a fence on the edge is half as thick).
 * `joinA` / `joinB` run that end on by half a fence, so a chain of fences closes its corners.
 */
export function fencePoints(a: Point, b: Point, size: readonly [number, number], joinA = false, joinB = false): Point[] {
  const length = dist(a, b);
  const ux = (b[0] - a[0]) / length;
  const uy = (b[1] - a[1]) / length;
  const h = FENCE_HALF_M;
  const hold = (v: number, max: number) => Math.min(Math.max(v, 0), max);
  // held inside the map before widening, so a run-on at a map corner does not fold two corners onto one point
  const grow = (p: Point, sign: number): Point => [hold(p[0] + sign * ux * h, size[0]), hold(p[1] + sign * uy * h, size[1])];
  const from = joinA ? grow(a, -1) : a;
  const to = joinB ? grow(b, 1) : b;
  const nx = -uy * h;
  const ny = ux * h;
  const clamp = (v: number, max: number) => round3(hold(v, max));
  return [
    [from[0] - nx, from[1] - ny],
    [to[0] - nx, to[1] - ny],
    [to[0] + nx, to[1] + ny],
    [from[0] + nx, from[1] + ny],
  ].map(([x, y]) => [clamp(x, size[0]), clamp(y, size[1])] as Point);
}
