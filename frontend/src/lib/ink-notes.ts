import type { Point, RuleResult } from "@/lib/api";
import { planRuleMarks, sortRules } from "@/lib/map-2d";
import { FOV_DEG } from "@/lib/scene-view";

/** One failed rule's line on a note. */
export interface InkNoteLine {
  id: number;
  text: string;
  kind: RuleResult["kind"];
}

/** A handwritten note standing on the map at `(x, y)` metres; failed rules whose spots are close share one. */
export interface InkNote {
  /** The ids of its rules, for React. */
  key: string;
  x: number;
  y: number;
  lines: InkNoteLine[];
}

// What a chip takes of the screen, in pixels (text-xs Kalam): the widest line, one line's height, the pin.
export const CHIP_WIDTH_PX = 180;
export const LINE_HEIGHT_PX = 17;
export const PIN_PX = 12;
// The viewer is at least this tall (px), as measured on the run view at its default size.
const VIEW_HEIGHT_PX = 300;
// The default camera looks down at this angle (`orbitPose`).
const TILT_SIN = Math.sin(0.9);

/** Metres on the floor per screen pixel at the default orbit view (the camera backs off 0.95 of the map's longer side). */
export function metresPerPixel(size: readonly [number, number]): number {
  const distance = 0.95 * Math.max(size[0], size[1], 1);
  return (2 * distance * Math.tan((FOV_DEG * Math.PI) / 360)) / VIEW_HEIGHT_PX;
}

/** How far a chip with this many lines stands up the map from its spot at the default view, in metres. */
export function noteHeightM(lines: number, size: readonly [number, number]): number {
  return ((lines * LINE_HEIGHT_PX + PIN_PX) * metresPerPixel(size)) / TILT_SIN;
}

/** Where a rule's note goes: its one point, the middle of two, else the first, kept inside the map. */
function anchor(points: readonly Point[], size: readonly [number, number]): Point {
  const at: Point =
    points.length === 2
      ? [(points[0][0] + points[1][0]) / 2, (points[0][1] + points[1][1]) / 2]
      : [points[0][0], points[0][1]];
  return [Math.min(Math.max(at[0], 0), size[0]), Math.min(Math.max(at[1], 0), size[1])];
}

/**
 * One note per cluster of failed rules that have a place. Notes whose chips would overlap at the default
 * view (closer than a chip's footprint, measured on the floor) merge into one note with a line per rule,
 * standing at the middle of their spots; the rules keep the sheet's order (musts first).
 */
export function inkNotes(
  rules: readonly RuleResult[] | undefined,
  size: readonly [number, number],
): InkNote[] {
  const perPixel = metresPerPixel(size);
  const widthM = CHIP_WIDTH_PX * perPixel;

  const clusters = sortRules((rules ?? []).filter((r) => !r.passed && r.location?.length)).map((rule) => {
    const [x, y] = anchor(rule.location, size);
    return { spots: [[x, y]] as Point[], x, y, rules: [rule] };
  });

  // A chip stands up from its spot: its height is its lines and its pin.
  const height = (c: (typeof clusters)[number]) => noteHeightM(c.rules.length, size);
  for (let merged = true; merged; ) {
    merged = false;
    outer: for (let i = 0; i < clusters.length; i++) {
      for (let j = i + 1; j < clusters.length; j++) {
        const [a, b] = [clusters[i], clusters[j]];
        // chips rise toward smaller y from their spots: the two vertical spans meet
        const overlap = Math.abs(a.x - b.x) < widthM && a.y - height(a) < b.y && b.y - height(b) < a.y;
        if (!overlap) continue;
        a.spots.push(...b.spots);
        a.rules.push(...b.rules);
        a.x = a.spots.reduce((sum, s) => sum + s[0], 0) / a.spots.length;
        a.y = a.spots.reduce((sum, s) => sum + s[1], 0) / a.spots.length;
        clusters.splice(j, 1);
        merged = true;
        break outer;
      }
    }
  }
  // However the merges went, a chip reads as the sheet does: musts first, then by number.
  return clusters.map(({ x, y, rules: members }) => {
    const lines = sortRules(members).map((r) => ({ id: r.id, text: `${r.id}. ${r.name}`, kind: r.kind }));
    return { key: lines.map((l) => l.id).join("-"), x, y, lines };
  });
}

/** A failed rule's own spot, drawn as a numbered dot like the 2D map's badge. */
export interface InkDot {
  key: string;
  id: number;
  kind: RuleResult["kind"];
  x: number;
  y: number;
}

export const DOT_PX = 16;

/**
 * One dot per place of each failed rule, where the 2D map puts its badge (one point, that point; two, the middle;
 * three or more, each), moved apart so dots do not sit on each other. A note's pin may point at the middle of
 * several rules; the dots say where each one is.
 */
export function inkDots(rules: readonly RuleResult[] | undefined, size: readonly [number, number]): InkDot[] {
  const radiusM = (DOT_PX / 2) * metresPerPixel(size);
  return planRuleMarks(rules ?? [], radiusM, { size }).badges.map(({ rule, at }, i) => ({
    key: `dot-${rule.id}-${i}`,
    id: rule.id,
    kind: rule.kind,
    x: at[0],
    y: at[1],
  }));
}
