import type { Check, Point, RuleResult, RunVersion } from "@/lib/api";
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

/** The sentence a marker's tooltip and the list item show. */
export function ruleText(rule: RuleResult): string {
  return `Rule ${rule.id} (${rule.kind}): ${rule.name}. ${rule.explanation}`;
}
