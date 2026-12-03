import type { Check, KillZones, Playtest, Point, RuleResult, RunVersion, Scene } from "@/lib/api";
import type { Layout } from "@/lib/layout";

/** The newest layout version of a run, or null when it has none. */
export function newestVersion(versions: readonly RunVersion[]): number | null {
  return versions.length ? Math.max(...versions.map((v) => v.version)) : null;
}

/** The check result, only if it was computed on the newest layout; after a fix it is out of date. */
export function currentCheck(check: Check | null, versions: readonly RunVersion[]): Check | null {
  const newest = newestVersion(versions);
  return check && newest !== null && check.layout_version === newest ? check : null;
}

/** The playtest, only if it was played on the newest layout; after a fix it is out of date. */
export function currentPlaytest(playtest: Playtest | null, versions: readonly RunVersion[]): Playtest | null {
  const newest = newestVersion(versions);
  return playtest && newest !== null && playtest.layout_version === newest ? playtest : null;
}

/** The scene, only if it was built from the newest layout. */
export function currentScene(scene: Scene | null, versions: readonly RunVersion[]): Scene | null {
  const newest = newestVersion(versions);
  return scene && newest !== null && scene.layout_version === newest ? scene : null;
}

export interface KillCell {
  x: number;
  y: number;
  w: number;
  h: number;
  count: number;
  /** 0 to 1, against the busiest cell. */
  share: number;
}

/** The cells with kills, in metres and clipped to the map; origin top-left. */
export function killCells(zones: KillZones, size: readonly [number, number]): KillCell[] {
  const { cell_m: cell, counts } = zones;
  const most = Math.max(0, ...counts.flat());
  if (!(cell > 0) || most <= 0) return [];
  const cells: KillCell[] = [];
  counts.forEach((row, r) =>
    row.forEach((count, c) => {
      const x = c * cell;
      const y = r * cell;
      if (count > 0 && x < size[0] && y < size[1]) {
        cells.push({ x, y, w: Math.min(cell, size[0] - x), h: Math.min(cell, size[1] - y), count, share: count / most });
      }
    }),
  );
  return cells;
}

/** Rule 12: every win share within 45-55% is fair. */
export const FAIR_BAND: readonly [number, number] = [0.45, 0.55];

const tenth = (n: number) => (n * 100).toFixed(1);

/**
 * A win rate in percent, one decimal. A rate outside the fair band gets more decimals until the number
 * shown is outside it too, so "45.0" never stands next to "Leans B".
 */
export function ratePercent(rate: number): string {
  const [lo, hi] = FAIR_BAND;
  if (rate >= lo && rate <= hi) return tenth(rate);
  for (let digits = 1; digits <= 6; digits++) {
    const text = (rate * 100).toFixed(digits);
    const shown = Number(text) / 100;
    if (shown < lo || shown > hi) return text;
  }
  // Rounding away from the band, as a last resort.
  return ((rate < lo ? Math.floor(rate * 1e8) : Math.ceil(rate * 1e8)) / 1e6).toFixed(6);
}

/** A win rate with its interval, such as "52.0% (48.1-56.0%)"; null when no round was decided. */
export function rateText(rate: number | null, interval: readonly [number, number] | null): string {
  if (rate === null) return "no decided rounds";
  return interval
    ? `${ratePercent(rate)}% (${tenth(interval[0])}-${tenth(interval[1])}%)`
    : `${ratePercent(rate)}%`;
}

/** Why a layout cannot be drawn, or null. */
export function layoutProblem(layout: Layout): string | null {
  const [w, h] = layout.size_m ?? [];
  if (![w, h].every((n) => Number.isFinite(n) && n > 0)) return "The map has no usable size.";
  if (!Array.isArray(layout.walls) || !Array.isArray(layout.covers) || !layout.markers) {
    return "The map is missing parts.";
  }
  return null;
}

/** Must rules first, then by number. */
export function sortRules(rules: readonly RuleResult[]): RuleResult[] {
  const rank = (rule: RuleResult) => (rule.kind === "must" ? 0 : 1);
  return [...rules].sort((a, b) => rank(a) - rank(b) || a.id - b.id);
}

export interface RuleBadge {
  rule: RuleResult;
  /** Where the badge is drawn, nudged off any badge already there. */
  at: Point;
}

export interface RuleLine {
  rule: RuleResult;
  from: Point;
  to: Point;
}

export interface RuleMarks {
  badges: RuleBadge[];
  lines: RuleLine[];
}

export interface PlaceOptions {
  /** Spots to keep clear of, such as the spawns and the objective, and the room each needs. */
  avoid?: readonly Point[];
  avoidRadius?: number;
  /** The map size in metres: badges stay inside it. */
  size?: readonly [number, number];
}

/**
 * Where each failed rule is drawn, from its `location` points alone:
 * none gives no mark, one a badge on the point, two a dashed line with the badge on its middle,
 * three or more a badge on each point. Badges that would overlap are moved apart, inside the map.
 */
export function planRuleMarks(
  rules: readonly RuleResult[],
  badgeRadius: number,
  { avoid = [], avoidRadius = 0, size }: PlaceOptions = {},
): RuleMarks {
  const badges: RuleBadge[] = [];
  const lines: RuleLine[] = [];
  const step = badgeRadius * 2.1;
  const nudges: Point[] = [
    [0, 0], [1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [-1, 1], [1, -1], [-1, -1],
  ];
  const clamp = ([x, y]: Point): Point =>
    size
      ? [
          Math.min(Math.max(x, badgeRadius), Math.max(badgeRadius, size[0] - badgeRadius)),
          Math.min(Math.max(y, badgeRadius), Math.max(badgeRadius, size[1] - badgeRadius)),
        ]
      : [x, y];
  const inside = ([x, y]: Point) =>
    !size || (x >= badgeRadius && y >= badgeRadius && x <= size[0] - badgeRadius && y <= size[1] - badgeRadius);
  // How much room a spot has, as a share of what a badge needs (1 or more is free).
  const room = ([x, y]: Point) =>
    Math.min(
      ...badges.map(({ at }) => Math.hypot(at[0] - x, at[1] - y) / (step * 0.95)),
      ...avoid.map(([ax, ay]) => Math.hypot(ax - x, ay - y) / (badgeRadius + avoidRadius)),
      1,
    );

  for (const rule of sortRules(rules.filter((r) => !r.passed))) {
    const points = rule.location ?? [];
    if (points.length === 2) lines.push({ rule, from: points[0], to: points[1] });
    const anchors: Point[] =
      points.length === 2
        ? [[(points[0][0] + points[1][0]) / 2, (points[0][1] + points[1][1]) / 2]]
        : points;
    for (const anchor of anchors) {
      const [x, y] = clamp(anchor);
      const candidates: Point[] = [[x, y]];
      for (let ring = 1; ring <= 12; ring++) {
        for (const [dx, dy] of nudges) {
          const candidate: Point = [x + (dx * step * ring) / 2, y + (dy * step * ring) / 2];
          if (dx || dy) if (inside(candidate)) candidates.push(candidate);
        }
      }
      // The first spot with room; if every one is crowded, the one with the most room.
      let at = candidates.find((c) => room(c) >= 1);
      if (!at) at = candidates.reduce((best, c) => (room(c) > room(best) ? c : best));
      badges.push({ rule, at });
    }
  }
  return { badges, lines };
}

/** Kill-zone cell opacity from the quietest to the busiest cell, light enough for the walls to read over it. */
export const KILL_OPACITY = { min: 0.1, max: 0.5 } as const;

export const killOpacity = (share: number) => KILL_OPACITY.min + (KILL_OPACITY.max - KILL_OPACITY.min) * Math.sqrt(share);

/** The short handwritten note at a picked rule's mark, such as "52.3 m". */
export function ruleNote(rule: RuleResult): string {
  if (rule.value === null || !["m", "s", "%"].includes(rule.unit)) return `rule ${rule.id}`;
  const value = Number.isInteger(rule.value) ? String(rule.value) : rule.value.toFixed(1);
  return rule.unit === "%" ? `rule ${rule.id}: ${value}%` : `rule ${rule.id}: ${value} ${rule.unit}`;
}

// Rule 3 at 0 s means the enemy sees the spawn from its own spawn; "in only 0.0 s" hides that.
const CAMP_AT_ZERO = /An enemy from spawn ([AB]) reaches a spot that sees spawn ([AB]) in only 0\.0 s/g;

/** Rule sentences from the server in plain words, also where they are quoted inside a longer text. */
export function plainRuleWords(text: string): string {
  return text.replace(CAMP_AT_ZERO, "An enemy sees spawn $2 right from spawn $1");
}

/** A rule's explanation in plain words for the page. */
export function ruleExplanation(rule: RuleResult): string {
  return plainRuleWords(rule.explanation);
}

/** The sentence a marker's tooltip and the list item show. */
export function ruleText(rule: RuleResult): string {
  return `Rule ${rule.id} (${rule.kind}): ${rule.name}. ${ruleExplanation(rule)}`;
}
