import { WALL_M, pointsAttr } from "@/components/map-shapes";
import type { Point } from "@/lib/api";

const style = (line: number) => ({ strokeWidth: line * 1.1, strokeDasharray: `${line * 2.2} ${line * 1.4}`, strokeLinejoin: "round" as const });
const CLASS = "fill-destructive/10 stroke-destructive";

/** A removed cover: a red dashed outline with a faint red fill, empty inside. */
export function RemovedCover({ points, line }: { points: readonly Point[]; line: number }) {
  return <polygon data-kind="removed-cover" points={pointsAttr(points)} className={CLASS} {...style(line)} />;
}

/** A removed wall span: a red dashed box along the span, wider than the wall so it reads as a box. */
export function RemovedWall({ a, b, unit, line }: { a: Point; b: Point; unit: number; line: number }) {
  const half = Math.max(unit / 50, WALL_M * 2) / 2;
  const length = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  const nx = (-(b[1] - a[1]) / length) * half;
  const ny = ((b[0] - a[0]) / length) * half;
  const box: Point[] = [
    [a[0] + nx, a[1] + ny],
    [b[0] + nx, b[1] + ny],
    [b[0] - nx, b[1] - ny],
    [a[0] - nx, a[1] - ny],
  ];
  return <polygon data-kind="removed-wall" points={pointsAttr(box)} className={CLASS} {...style(line)} />;
}
