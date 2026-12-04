import type { FixOption, FixRoundKind, Point, RuleResult, TodayPlay } from "@/lib/api";
import type { Cover, Layout, Wall } from "@/lib/layout";
import { FAIR_BAND, layoutProblem, ratePercent } from "@/lib/map-2d";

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

export interface RuleInfo {
  kind: "must" | "suggest";
  explanation: string;
}

const GOAL_INFO: RuleInfo = { kind: "must", explanation: "Each side should win 45-55% of the bots' decided rounds." };

/** Rule id to its kind and what the check said; the bots' goal is a must rule. */
export function ruleInfo(rules: readonly Pick<RuleResult, "id" | "kind" | "explanation">[] | null | undefined): Map<number, RuleInfo> {
  const info = new Map<number, RuleInfo>([[GOAL_RULE.id, GOAL_INFO]]);
  for (const rule of rules ?? []) info.set(rule.id, { kind: rule.kind, explanation: rule.explanation });
  return info;
}

/** The rules plus rule 12 as a failing rule when the bots found the map unfair; the list as it was when they did not. */
export function withBotsRule<R extends RuleResult>(rules: readonly R[], playtest: (Pick<TodayPlay, "normal" | "swapped" | "spawn_a_win_rate"> & { fair: boolean; borderline?: boolean }) | null | undefined): (R | RuleResult)[] {
  if (!playtest || playtest.fair || rules.some((r) => r.id === GOAL_RULE.id)) return [...rules];
  const bots = (botsShare(playtest) ?? "Bots: unfair") + (playtest.borderline ? " (borderline)" : "");
  const goal: RuleResult = {
    ...GOAL_RULE,
    kind: "must",
    passed: false,
    value: null,
    threshold: null,
    unit: "",
    explanation: `${bots}. ${GOAL_INFO.explanation}`,
    location: [],
  };
  return [...rules, goal];
}

const SIGHTLINE_RULE = 8;

/** The long sight lines (start, end) of the rules a fix is for; the check marks rule 8 with its two ends. */
export function sightLines(ids: readonly number[], rules: readonly Pick<RuleResult, "id" | "location">[] | null | undefined): [Point, Point][] {
  return (rules ?? []).flatMap((rule) =>
    rule.id === SIGHTLINE_RULE && ids.includes(rule.id) && rule.location?.length === 2
      ? [[rule.location[0], rule.location[1]] as [Point, Point]]
      : [],
  );
}

/** A line a card draws on its Now map. */
export interface Lane {
  rule: number;
  kind: "sight" | "walk";
  points: Point[];
}

/**
 * The lines of the rules this card clears, from the question's `lanes`. A question without them
 * (asked before they were sent) falls back to the rule 8 line of the check, for the rules it fixes.
 */
export function cardLanes(
  option: Pick<FixOption, "id" | "fixes">,
  lanes: unknown,
  rules: readonly Pick<RuleResult, "id" | "location">[] | null | undefined,
): Lane[] {
  if (!Array.isArray(lanes)) {
    return sightLines(option.fixes, rules).map(([a, b]) => ({ rule: SIGHTLINE_RULE, kind: "sight", points: [a, b] }));
  }
  return lanes.flatMap((raw) => {
    const lane = raw as Loose | null;
    const ok =
      !!lane &&
      typeof lane.rule === "number" &&
      (lane.kind === "sight" || lane.kind === "walk") &&
      Array.isArray(lane.points) &&
      lane.points.length >= 2 &&
      lane.points.every(isPoint) &&
      Array.isArray(lane.options) &&
      lane.options.includes(option.id);
    return ok ? [{ rule: lane.rule as number, kind: lane.kind as Lane["kind"], points: lane.points as Point[] }] : [];
  });
}

const LANE_CAPTIONS: Record<number, string> = {
  2: "The dashed line is where the spawns see each other.",
  5: "The dashed line is where a spawn sees X.",
  8: "The dashed line is the long sight line this fix blocks.",
  11: "The dotted lines are the walks to X this fix evens out.",
};

/** One caption per rule drawn, in the order the lines come. */
export function laneCaptions(lanes: readonly Lane[]): string[] {
  return [...new Set(lanes.map((lane) => lane.rule))].flatMap((rule) => (LANE_CAPTIONS[rule] ? [LANE_CAPTIONS[rule]] : []));
}

// Enough digits that a share just out of the band never reads as 55.0%.
const percent = (share: number) => `${ratePercent(share)}%`;
const outOfBand = (rate: number | null): rate is number => rate !== null && (rate < FAIR_BAND[0] || rate > FAIR_BAND[1]);

/** Today's bots for the rule 12 chip: the side the pooled share leans to, else the share furthest from even. */
export function botsShare(today: Pick<TodayPlay, "normal" | "swapped" | "spawn_a_win_rate"> | null | undefined): string | null {
  if (!today) return null;
  const pooled = today.spawn_a_win_rate;
  if (outOfBand(pooled)) return pooled > 0.5 ? `Bots: leans A, ${percent(pooled)}` : `Bots: leans B, ${percent(1 - pooled)}`;
  const normal = today.normal?.a_win_rate ?? null;
  const swapped = today.swapped?.a_win_rate ?? null;
  const worst = [normal, swapped].filter(outOfBand).sort((p, q) => Math.abs(q - 0.5) - Math.abs(p - 0.5))[0];
  if (worst !== undefined) return `Bots: team A wins ${percent(worst)}`;
  // An arrangement with no decided round fails the goal too: say which one has no number.
  if (pooled === null || (normal === null && swapped === null)) return "Bots: not measured";
  if (normal === null) return "Bots: not measured as laid out";
  if (swapped === null) return "Bots: not measured with sides swapped";
  return null;
}

/** Hover text for a fair card whose range holds a band edge; null when the card is not borderline. */
export function borderlineTip(option: Pick<FixOption, "normal" | "swapped" | "borderline">): string | null {
  if (!option.borderline) return null;
  const bars = [
    ["as laid out", option.normal],
    ["sides swapped", option.swapped],
  ] as const;
  for (const [where, side] of bars) {
    const range = side?.a_win_ci95;
    const rate = side?.a_win_rate;
    if (!side?.borderline || !range || typeof rate !== "number") continue;
    const edge = rate < 0.5 ? range[0] : range[1];
    return `Fair on this test, but ${where} could be ${(edge * 100).toFixed(1)}%: another playtest may say unfair`;
  }
  return null;
}

/** Kills near X as a whole percent; null when it was not measured. */
export function killsText(share: number | null): string {
  return share === null ? "not measured" : `${Math.round(share * 100)}%`;
}

/** What the change cost means; the numbers are the base costs in config/fix_rounds.toml, which a test pins. */
export const COST_TIP =
  // not-a-prompt: hover help shown to the user
  "How big the change is. Each kind of change has a base cost: spawn 1, X 2, cover 3 to 5, wall 5 to 6. Moving a spawn, X or cover adds 1 for every 4 m moved. Lower is a smaller change.";

/** The change cost for display: at most two decimals, none when whole (2, 2.25, 2.39). */
export function costText(cost: number): string {
  return String(Math.round(cost * 100) / 100);
}

/**
 * The parts of a removed wall that no added wall covers now: the end a shortened wall lost,
 * or the gap an opened wall left. Added walls off the wall's line are ignored.
 */
export function uncoveredParts(removed: Wall, added: readonly Wall[]): Wall[] {
  const [ax, ay] = removed.a;
  const dx = removed.b[0] - ax;
  const dy = removed.b[1] - ay;
  const length = Math.hypot(dx, dy);
  if (!(length > 0)) return [removed];
  const along = ([x, y]: readonly number[]) => ((x - ax) * dx + (y - ay) * dy) / length;
  const across = ([x, y]: readonly number[]) => Math.abs((x - ax) * dy - (y - ay) * dx) / length;
  const covered = added
    .filter((w) => across(w.a) < 0.05 && across(w.b) < 0.05)
    .map((w) => [Math.min(along(w.a), along(w.b)), Math.max(along(w.a), along(w.b))] as const)
    .sort((p, q) => p[0] - q[0]);
  const at = (t: number): [number, number] => [ax + (dx * t) / length, ay + (dy * t) / length];
  const parts: Wall[] = [];
  let from = 0;
  for (const [lo, hi] of covered) {
    if (lo - from > 0.05) parts.push({ a: at(from), b: at(Math.min(lo, length)) });
    from = Math.max(from, hi);
  }
  if (length - from > 0.05) parts.push({ a: at(from), b: at(length) });
  return parts;
}

type Loose = Record<string, unknown>;
const isPoint = (p: unknown): boolean =>
  Array.isArray(p) && p.length === 2 && p.every((n) => typeof n === "number" && Number.isFinite(n));
const isNumberOrNull = (n: unknown): boolean => n === null || (typeof n === "number" && Number.isFinite(n));
const isSide = (s: unknown): boolean => {
  const side = s as Loose | null;
  if (!side || typeof side !== "object") return false;
  const ci = side.a_win_ci95;
  return (
    isNumberOrNull(side.a_win_rate) &&
    (ci === null || (Array.isArray(ci) && ci.length === 2 && ci.every((n) => isNumberOrNull(n))))
  );
};

/** Whether a layout can be drawn: a size, and every wall, cover and marker in place. */
export function drawable(layout: unknown): layout is Layout {
  const l = layout as Layout | null;
  if (!l || typeof l !== "object" || layoutProblem(l)) return false;
  return (
    l.walls.every((w) => !!w && isPoint(w.a) && isPoint(w.b)) &&
    l.covers.every((c) => !!c && Array.isArray(c.points) && c.points.every(isPoint)) &&
    MARKER_KEYS.every((key) => isPoint(l.markers[key]))
  );
}

/** Whether a fix-round question has everything the cards read; if not, they must not be drawn. */
export function cardsReady(question: Loose): boolean {
  return (
    typeof question.round === "number" &&
    typeof question.rounds === "number" &&
    typeof question.stop === "string" &&
    optionsReady(question)
  );
}

/** The same for the Openings question, which has no round and no stop. */
export function openingsReady(question: Loose): boolean {
  return Array.isArray(question.options) && question.options.length > 0 && optionsReady(question);
}

function optionsReady(question: Loose): boolean {
  const options = question.options;
  const failing = question.failing;
  return (
    Array.isArray(options) &&
    Array.isArray(failing) &&
    failing.every((n) => typeof n === "number") &&
    options.every((raw) => {
      const o = raw as Loose | null;
      return (
        !!o &&
        typeof o.cost === "number" &&
        Number.isFinite(o.cost) &&
        typeof o.reason === "string" &&
        isNumberOrNull(o.kills_near_x) &&
        Array.isArray(o.fixes) &&
        o.fixes.every((n) => typeof n === "number") &&
        isSide(o.normal) &&
        isSide(o.swapped) &&
        drawable(o.before) &&
        drawable(o.after)
      );
    })
  );
}

const polygonArea = (points: readonly Point[]) =>
  Math.abs(points.reduce((sum, [x, y], i) => sum + x * points[(i + 1) % points.length][1] - points[(i + 1) % points.length][0] * y, 0)) / 2;

function convexHull(points: readonly Point[]): Point[] {
  const sorted = [...points].sort((p, q) => p[0] - q[0] || p[1] - q[1]);
  const cross = (o: Point, a: Point, b: Point) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const half = (list: Point[]) => {
    const out: Point[] = [];
    for (const p of list) {
      while (out.length >= 2 && cross(out[out.length - 2], out[out.length - 1], p) <= 0) out.pop();
      out.push(p);
    }
    out.pop();
    return out;
  };
  return [...half(sorted), ...half([...sorted].reverse())];
}

/** The part of `subject` on one side of the line a to b (inside: left of it). */
function clipHalf(subject: readonly Point[], a: Point, b: Point, inside: boolean): Point[] {
  const side = (p: Point) => ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) * (inside ? 1 : -1);
  const out: Point[] = [];
  subject.forEach((p, i) => {
    const q = subject[(i + 1) % subject.length];
    const [sp, sq] = [side(p), side(q)];
    if (sp >= 0) out.push(p);
    if (sp >= 0 !== sq >= 0) {
      const t = sp / (sp - sq);
      out.push([p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t]);
    }
  });
  return out;
}

const MIN_GONE_M2 = 0.05;

/** What of a removed cover no cover on the new map stands on (convex hulls): nothing for a height change or a growth, the leftover for a shrink or a move. */
export function uncoveredCover(removed: Cover, kept: readonly Cover[]): Point[][] {
  let pieces: Point[][] = [removed.points as Point[]];
  for (const cover of kept) {
    const hull = convexHull(cover.points as Point[]);
    if (hull.length < 3) continue;
    pieces = pieces.flatMap((piece) => {
      const rest: Point[][] = [];
      let within = piece;
      for (let i = 0; i < hull.length && within.length >= 3; i++) {
        const [a, b] = [hull[i], hull[(i + 1) % hull.length]];
        rest.push(clipHalf(within, a, b, false));
        within = clipHalf(within, a, b, true);
      }
      return rest.filter((r) => r.length >= 3 && polygonArea(r) > MIN_GONE_M2);
    });
  }
  return pieces;
}

/** The pieces a fix takes away, as footprints to draw: the cover area and the wall parts nothing on the new map stands on. */
export function removedPieces(before: Layout, after: Layout): { covers: Point[][]; walls: Wall[] } {
  const diff = diffLayouts(before, after);
  return {
    covers: diff.removedCovers.flatMap((c) => uncoveredCover(c, after.covers)),
    walls: diff.removedWalls.flatMap((w) => uncoveredParts(w, diff.addedWalls)),
  };
}
