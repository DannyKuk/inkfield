import type { FixRoundKind, Point, RuleResult } from "@/lib/api";
import type { Cover, Layout, Wall } from "@/lib/layout";

export type MarkerKey = "spawn_a" | "spawn_b" | "objective";

export interface MovedMarker {
  key: MarkerKey;
  from: Point;
  to: Point;
}

/** What differs between two layouts: the card outlines these. */
export interface LayoutDiff {
  moved: MovedMarker[];
  addedWalls: Wall[];
  removedWalls: Wall[];
  addedCovers: Cover[];
  removedCovers: Cover[];
}

const MARKER_KEYS: MarkerKey[] = ["spawn_a", "spawn_b", "objective"];
// Anything under a centimetre is rounding, not a change.
const num = (n: number) => (Math.round(n * 100) / 100).toFixed(2);
const pointKey = ([x, y]: readonly number[]) => `${num(x)},${num(y)}`;
const wallKey = (w: Wall) => [pointKey(w.a), pointKey(w.b)].sort().join("|");
// A cover is the same shape whichever corner the list starts at, or which way it runs.
const coverKey = (c: Cover) => {
  const keys = c.points.map(pointKey);
  const ring = (list: string[]) => list.map((_, i) => [...list.slice(i), ...list.slice(0, i)].join("|"));
  return `${c.height}:${[...ring(keys), ...ring([...keys].reverse())].sort()[0]}`;
};

function split<T>(before: readonly T[], after: readonly T[], key: (item: T) => string) {
  const had = new Set(before.map(key));
  const has = new Set(after.map(key));
  return {
    added: after.filter((item) => !had.has(key(item))),
    removed: before.filter((item) => !has.has(key(item))),
  };
}

/** What a fix changes, found by comparing the two maps. */
export function diffLayouts(before: Layout, after: Layout): LayoutDiff {
  const moved = MARKER_KEYS.filter((key) => pointKey(before.markers[key]) !== pointKey(after.markers[key])).map(
    (key) => ({ key, from: before.markers[key] as Point, to: after.markers[key] as Point }),
  );
  const walls = split(before.walls, after.walls, wallKey);
  const covers = split(before.covers, after.covers, coverKey);
  return {
    moved,
    addedWalls: walls.added,
    removedWalls: walls.removed,
    addedCovers: covers.added,
    removedCovers: covers.removed,
  };
}

export const ROUND_NAMES: Record<FixRoundKind, string> = {
  spawns: "Spawns",
  objective: "Objective",
  obstacles: "Obstacles",
  structure: "Structure",
};

/** The bots' fairness goal is not a rule of the check, so its name lives here. */
const GOAL_RULE = { id: 12, name: "Bots say fair" };

/** Rule id to name, from the check; the goal rule is added. */
export function ruleNames(rules: readonly Pick<RuleResult, "id" | "name">[] | null | undefined): Map<number, string> {
  const names = new Map<number, string>([[GOAL_RULE.id, GOAL_RULE.name]]);
  for (const rule of rules ?? []) names.set(rule.id, rule.name);
  return names;
}

/** "Rule 5: X not visible from a spawn", or just "Rule 5" when the name is not known. */
export function ruleTip(id: number, names: ReadonlyMap<number, string>): string {
  const name = names.get(id);
  return name ? `Rule ${id}: ${name}` : `Rule ${id}`;
}

/** "Rule 3 still fails", "Rules 3 and 12 still fail", "Rules 2, 5 and 12 still fail"; empty for none. */
export function stillFailing(ids: readonly number[]): string {
  if (!ids.length) return "";
  if (ids.length === 1) return `Rule ${ids[0]} still fails`;
  const head = ids.slice(0, -1).join(", ");
  return `Rules ${head} and ${ids[ids.length - 1]} still fail`;
}

/** Kills near X as a whole percent; null when it was not measured. */
export function killsText(share: number | null): string {
  return share === null ? "not measured" : `${Math.round(share * 100)}%`;
}
