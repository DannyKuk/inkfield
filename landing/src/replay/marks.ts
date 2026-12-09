// Where each failing rule is marked on the model, from its saved `location` points alone, placed as the app places them.
import type { Point, RuleRow } from "./data.ts";

export interface RuleMark {
  id: number;
  name: string;
  kind: RuleRow["kind"];
  location: Point[];
}

export interface MarkDot {
  id: number;
  kind: RuleRow["kind"];
  /** Where the numbered dot sits, nudged off any dot already there. */
  at: Point;
}

export interface MarkLine {
  id: number;
  kind: RuleRow["kind"];
  from: Point;
  to: Point;
}

export interface Marks {
  rules: RuleMark[];
  dots: MarkDot[];
  lines: MarkLine[];
}

/** The dot's size on screen in px; the room it needs on the floor follows from the app's view, as the app works it out. */
export const DOT_PX = 18;
const VIEW_HEIGHT_PX = 300;
const APP_FOV_DEG = 55;

export function dotRadiusM(size: readonly [number, number]): number {
  const distance = 0.95 * Math.max(size[0], size[1], 1);
  return (DOT_PX / 2) * ((2 * distance * Math.tan((APP_FOV_DEG * Math.PI) / 360)) / VIEW_HEIGHT_PX);
}

/** The failing rules that have a place on the map, musts first, then by number. */
export function failingWithPlace(rows: readonly RuleRow[]): RuleMark[] {
  return rows
    .filter((r) => !r.passed && r.location?.length)
    .map((r) => ({ id: r.id, name: r.name, kind: r.kind, location: r.location! }))
    .sort((a, b) => (a.kind === "must" ? 0 : 1) - (b.kind === "must" ? 0 : 1) || a.id - b.id);
}

const NUDGES: Point[] = [
  [0, 0],
  [1, 0],
  [-1, 0],
  [0, 1],
  [0, -1],
  [1, 1],
  [-1, 1],
  [1, -1],
  [-1, -1],
];

/** One point: a dot on it; two: a dashed line, dot on its middle; three or more: a dot each; overlapping dots moved apart. */
export function planMarks(rows: readonly RuleRow[], size: readonly [number, number]): Marks {
  const rules = failingWithPlace(rows);
  const radius = dotRadiusM(size);
  const step = radius * 2.1;
  const dots: MarkDot[] = [];
  const lines: MarkLine[] = [];
  const clamp = ([x, y]: Point): Point => [
    Math.min(Math.max(x, radius), Math.max(radius, size[0] - radius)),
    Math.min(Math.max(y, radius), Math.max(radius, size[1] - radius)),
  ];
  const inside = ([x, y]: Point) => x >= radius && y >= radius && x <= size[0] - radius && y <= size[1] - radius;
  // How much room a spot has, as a share of what a dot needs (1 or more is free).
  const room = ([x, y]: Point) => Math.min(...dots.map(({ at }) => Math.hypot(at[0] - x, at[1] - y) / (step * 0.95)), 1);

  for (const rule of rules) {
    const points = rule.location;
    if (points.length === 2) lines.push({ id: rule.id, kind: rule.kind, from: points[0], to: points[1] });
    const anchors: Point[] = points.length === 2 ? [[(points[0][0] + points[1][0]) / 2, (points[0][1] + points[1][1]) / 2]] : points;
    for (const anchor of anchors) {
      const [x, y] = clamp(anchor);
      const candidates: Point[] = [[x, y]];
      for (let ring = 1; ring <= 12; ring++) {
        for (const [dx, dy] of NUDGES) {
          const candidate: Point = [x + (dx * step * ring) / 2, y + (dy * step * ring) / 2];
          if ((dx || dy) && inside(candidate)) candidates.push(candidate);
        }
      }
      // The first spot with room; if every one is crowded, the one with the most room.
      const at = candidates.find((c) => room(c) >= 1) ?? candidates.reduce((best, c) => (room(c) > room(best) ? c : best));
      dots.push({ id: rule.id, kind: rule.kind, at });
    }
  }
  return { rules, dots, lines };
}

const COUNT = ["no", "one", "two", "three", "four", "five", "six"];
const count = (n: number) => COUNT[n] ?? String(n);

/** The marks in words, for the 3D view's text alternative. */
export function describeMarks(marks: Marks): string {
  if (!marks.rules.length) return "";
  const parts = marks.rules.map((r) => {
    const where = r.location.length === 2 ? "a dashed line between two spots" : r.location.length === 1 ? "one spot" : `${count(r.location.length)} spots`;
    return `rule ${r.id}, ${r.name} (${r.kind === "must" ? "must" : "suggestion"}), at ${where}`;
  });
  return `Numbered dots mark the failing rules: ${parts.join("; ")}.`;
}
