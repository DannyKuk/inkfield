import type { RuleResult } from "@/lib/api";
import { planRuleMarks } from "@/lib/map-2d";

/** A failed rule's handwritten note, standing on the map at `(x, y)` metres. */
export interface InkNote {
  id: number;
  text: string;
  kind: RuleResult["kind"];
  x: number;
  y: number;
}

// Notes are wider than the 2D map's badges, so they are kept this far apart on the floor.
const NOTE_SPACING_M = 3;

/**
 * One note per failed rule that has a place, on the spot its 2D badge has (two points: the middle of them),
 * moved clear of other notes and kept inside the map. A rule with several badges gets its first.
 */
export function inkNotes(rules: readonly RuleResult[] | undefined, size: readonly [number, number]): InkNote[] {
  const notes: InkNote[] = [];
  const seen = new Set<number>();
  for (const { rule, at } of planRuleMarks(rules ?? [], NOTE_SPACING_M / 2.1, { size }).badges) {
    if (seen.has(rule.id)) continue;
    seen.add(rule.id);
    notes.push({ id: rule.id, text: `${rule.id}. ${rule.name}`, kind: rule.kind, x: at[0], y: at[1] });
  }
  return notes;
}
