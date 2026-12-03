import type { RuleResult } from "@/lib/api";
import { planRuleMarks, sortRules } from "@/lib/map-2d";
import { FOV_DEG } from "@/lib/scene-view";

/** One failed rule's line on the notes list. */
export interface InkNoteLine {
  id: number;
  text: string;
  kind: RuleResult["kind"];
}

// The viewer is at least this tall (px), as measured on the run view at its default size.
const VIEW_HEIGHT_PX = 300;

/** Metres on the floor per screen pixel at the default orbit view (the camera backs off 0.95 of the map's longer side). */
export function metresPerPixel(size: readonly [number, number]): number {
  const distance = 0.95 * Math.max(size[0], size[1], 1);
  return (2 * distance * Math.tan((FOV_DEG * Math.PI) / 360)) / VIEW_HEIGHT_PX;
}

/** One line per failed rule that has a place on the map (so a dot), read as the sheet does: musts first, then by number. */
export function inkNoteLines(rules: readonly RuleResult[] | undefined): InkNoteLine[] {
  return sortRules((rules ?? []).filter((r) => !r.passed && r.location?.length)).map((r) => ({
    id: r.id,
    text: `${r.id}. ${r.name}`,
    kind: r.kind,
  }));
}

/** A failed rule's own spot, drawn as a numbered dot like the 2D map's badge. */
export interface InkDot {
  key: string;
  id: number;
  name: string;
  kind: RuleResult["kind"];
  x: number;
  y: number;
}

export const DOT_PX = 16;

/**
 * One dot per place of each failed rule, where the 2D map puts its badge (one point, that point; two, the middle;
 * three or more, each), moved apart so dots do not sit on each other.
 */
export function inkDots(rules: readonly RuleResult[] | undefined, size: readonly [number, number]): InkDot[] {
  const radiusM = (DOT_PX / 2) * metresPerPixel(size);
  return planRuleMarks(rules ?? [], radiusM, { size }).badges.map(({ rule, at }, i) => ({
    key: `dot-${rule.id}-${i}`,
    id: rule.id,
    name: rule.name,
    kind: rule.kind,
    x: at[0],
    y: at[1],
  }));
}
