import type { Point, RuleResult } from "@/lib/api";
import { sortRules } from "@/lib/map-2d";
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
    return { spots: [[x, y]] as Point[], x, y, lines: [{ id: rule.id, text: `${rule.id}. ${rule.name}`, kind: rule.kind }] };
  });

  // A chip stands up from its spot: its height is its lines and its pin.
  const height = (c: (typeof clusters)[number]) => noteHeightM(c.lines.length, size);
  for (let merged = true; merged; ) {
    merged = false;
    outer: for (let i = 0; i < clusters.length; i++) {
      for (let j = i + 1; j < clusters.length; j++) {
        const [a, b] = [clusters[i], clusters[j]];
        // chips rise toward smaller y from their spots: the two vertical spans meet
        const overlap = Math.abs(a.x - b.x) < widthM && a.y - height(a) < b.y && b.y - height(b) < a.y;
        if (!overlap) continue;
        a.spots.push(...b.spots);
        a.lines.push(...b.lines);
        a.x = a.spots.reduce((sum, s) => sum + s[0], 0) / a.spots.length;
        a.y = a.spots.reduce((sum, s) => sum + s[1], 0) / a.spots.length;
        clusters.splice(j, 1);
        merged = true;
        break outer;
      }
    }
  }
  return clusters.map(({ x, y, lines }) => ({ key: lines.map((l) => l.id).join("-"), x, y, lines }));
}
