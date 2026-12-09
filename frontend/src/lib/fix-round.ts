import type { FixAction, FixOption, FixRoundKind, Point, RuleResult, TodayPlay } from "@/lib/api";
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
  suggestions: "Suggestions",
};

/** The normal fix rounds; rounds past them are the extra ones for an open suggestion. */
export const NORMAL_ROUNDS = 4;

/** "Fix round 2 of 4: Objective", or "Extra round 1: Suggestions" past the normal rounds. */
export function roundTitle(round: number, rounds: number, kind?: FixRoundKind | null): string {
  const name = kind ? `: ${ROUND_NAMES[kind] ?? kind}` : "";
  return round > rounds ? `Extra round ${round - rounds}${name}` : `Fix round ${round} of ${rounds}${name}`;
}

/** The round's short label in the history: "Round 2", or "Extra 1". */
export function roundLabel(round: number): string {
  return round > NORMAL_ROUNDS ? `Extra ${round - NORMAL_ROUNDS}` : `Round ${round}`;
}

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
  /** A walk's spawn, metres and seconds to X. */
  spawn?: "A" | "B";
  lengthM?: number;
  timeS?: number;
  /** The map a walk is on: as it is now (the default) or after the card. */
  phase?: "now" | "after";
  /** An after walk only: rule 11 passes on the card's map. Absent counts as yes (older questions drew only clearing cards). */
  clears?: boolean;
  /** A walk's rule 11 percentage on its map, and the rule's limit; absent in older questions. */
  gapPct?: number;
  limitPct?: number;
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
    if (!ok) return [];
    const out: Lane = { rule: lane.rule as number, kind: lane.kind as Lane["kind"], points: lane.points as Point[] };
    if (lane.kind === "walk") {
      if (lane.spawn === "A" || lane.spawn === "B") out.spawn = lane.spawn;
      if (typeof lane.length_m === "number") out.lengthM = lane.length_m;
      if (typeof lane.time_s === "number") out.timeS = lane.time_s;
      if (lane.phase === "after") out.phase = "after";
      if (typeof lane.clears === "boolean") out.clears = lane.clears;
      if (typeof lane.gap_pct === "number") out.gapPct = lane.gap_pct;
      if (typeof lane.limit_pct === "number") out.limitPct = lane.limit_pct;
    }
    return [out];
  });
}

const AFTER_WALKS = "The dotted lines are the walks to X after this fix.";
const CHANGED_WALKS = "The dotted lines are the walks to X this fix changes.";

const LANE_CAPTIONS: Record<number, string> = {
  2: "The dashed line is where the spawns see each other.",
  5: "The dashed line is where a spawn sees X.",
  8: "The dashed line is the long sight line this fix blocks.",
  11: "The dotted lines are the walks to X this fix evens out.",
};

/** The lanes drawn on a card's map: Now shows the current map's lines, After the walks on the changed map. */
export const lanesOf = (lanes: readonly Lane[], view: "before" | "after"): Lane[] =>
  lanes.filter((lane) => (lane.phase ?? "now") === (view === "after" ? "after" : "now"));

/** One caption per rule drawn on the map in `view`, in the order the lines come. */
export function laneCaptions(lanes: readonly Lane[], view: "before" | "after" = "before"): string[] {
  const shown = lanesOf(lanes, view);
  if (view === "after") return shown.length ? [AFTER_WALKS] : [];
  // A card that moves the walks without clearing rule 11 does not even them out.
  const partial = lanes.some((lane) => lane.kind === "walk" && lane.clears === false);
  const caption = (rule: number) => (rule === 11 && partial ? CHANGED_WALKS : LANE_CAPTIONS[rule]);
  return [...new Set(shown.map((lane) => lane.rule))].flatMap((rule) => (caption(rule) ? [caption(rule)] : []));
}

/** The label of a walk on the map: its spawn, metres and seconds to X; empty without the numbers. */
export function walkLabel(lane: Lane): string {
  if (lane.kind !== "walk" || !lane.spawn || lane.lengthM === undefined || lane.timeS === undefined) return "";
  return `${lane.spawn} ${lane.lengthM.toFixed(1)} m, ${lane.timeS.toFixed(1)} s`;
}

/** The point `share` (0 to 1) of the way along a line, for a label. */
export function pointAlong(points: readonly Point[], share: number): Point {
  const steps = points.slice(1).map((p, i) => Math.hypot(p[0] - points[i][0], p[1] - points[i][1]));
  let left = steps.reduce((sum, d) => sum + d, 0) * share;
  for (const [i, d] of steps.entries()) {
    if (left <= d || i === steps.length - 1) {
      const t = d > 0 ? Math.min(left / d, 1) : 0;
      return [points[i][0] + (points[i + 1][0] - points[i][0]) * t, points[i][1] + (points[i + 1][1] - points[i][1]) * t];
    }
    left -= d;
  }
  return points[0];
}

export type Keepout = { at: Point; radius: number };
export type Box = readonly [x0: number, y0: number, x1: number, y1: number];

const gapToBox = ([x, y]: Point, [x0, y0, x1, y1]: Box) => Math.hypot(x - Math.min(Math.max(x, x0), x1), y - Math.min(Math.max(y, y0), y1));
const boxesMeet = (p: Box, q: Box) => p[0] < q[2] && q[0] < p[2] && p[1] < q[3] && q[1] < p[3];

/**
 * Where a walk's label goes: along the walk, on `side` (1 below, -1 above) of it first, at the first
 * spot that is on the map and covers no marker circle and no placed label; else the least bad one.
 */
export function labelSpot(
  points: readonly Point[],
  text: string,
  size: number,
  side: 1 | -1,
  keepouts: readonly Keepout[],
  placed: readonly Box[],
  bounds: Point,
): { at: Point; box: Box } {
  const [halfW, halfH] = [text.length * size * 0.3, size * 0.6];
  let best: { at: Point; box: Box; cost: number } | null = null;
  for (const rise of [0.9, 1.8]) {
    for (const share of [0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8]) {
      for (const s of [side, -side]) {
        const [px, py] = pointAlong(points, share);
        const at: Point = [px, py + s * size * rise];
        const box: Box = [at[0] - halfW, at[1] - halfH, at[0] + halfW, at[1] + halfH];
        const off = Math.max(0, -box[0], -box[1], box[2] - bounds[0], box[3] - bounds[1]);
        const hit = keepouts.reduce((worst, k) => Math.max(worst, k.radius - gapToBox(k.at, box)), 0);
        const cost = off + hit + placed.filter((other) => boxesMeet(box, other)).length * size;
        if (cost === 0) return { at, box };
        if (!best || cost < best.cost) best = { at, box, cost };
      }
    }
  }
  return best!;
}

const seconds = (n: number) => `${n.toFixed(1)} s`;
const timeOf = (t: { a: number; b: number }, spawn: "A" | "B") => (spawn === "A" ? t.a : t.b);

const SAME_S = 0.05; // a walk time that moved less than this did not move
const CLOSE_S = 0.5; // walks this close read as about as fast

const sooner = (d: number) => `${seconds(Math.abs(d))} ${d < 0 ? "shorter" : "longer"}`;

/**
 * The effect of a card on the walks to X, in one plain line. A card that clears rule 11 names the spawn whose
 * walk changed (the one slower before, when both did); one that only moves the gap says which walks got shorter
 * or longer. Null without both spawns' times now and after, or when the gap did not move.
 */
export function walkEffect(lanes: readonly Lane[]): string | null {
  const times = (phase: "now" | "after") => {
    const walks = lanes.filter((lane) => lane.kind === "walk" && (lane.phase ?? "now") === phase);
    const a = walks.find((lane) => lane.spawn === "A")?.timeS;
    const b = walks.find((lane) => lane.spawn === "B")?.timeS;
    const rule = walks.find((lane) => lane.gapPct !== undefined);
    return a === undefined || b === undefined ? null : { a, b, pct: rule?.gapPct, limit: rule?.limitPct };
  };
  const now = times("now");
  const after = times("after");
  if (!now || !after || now.a === now.b) return null;
  const moved = (["A", "B"] as const).filter((s) => Math.abs(timeOf(after, s) - timeOf(now, s)) > SAME_S);
  const gapNow = Math.abs(now.a - now.b);
  const gap = Math.abs(after.a - after.b);
  if (lanes.some((lane) => lane.kind === "walk" && lane.phase === "after" && lane.clears === false)) {
    const change = (s: "A" | "B") => timeOf(after, s) - timeOf(now, s);
    const walks =
      moved.length === 1
        ? `${moved[0]}'s walk is ${sooner(change(moved[0]))}`
        : moved.length === 2
          ? `A's walk is ${sooner(change("A"))} and B's is ${sooner(change("B"))}`
          : "Both walks are within 0.1 s of before";
    if (now.pct !== undefined && after.pct !== undefined) {
      const limit = now.limit === undefined ? "" : `, limit ${now.limit.toFixed(1)}%`;
      return `${walks}; the walks now differ by ${after.pct.toFixed(1)}% of the slower one (was ${now.pct.toFixed(1)}%${limit}).`;
    }
    if (Math.abs(gap - gapNow) <= SAME_S) return null;
    return gap < gapNow ?`${walks}; the walks are still ${seconds(gap)} apart.` : `${walks}; the walks are now ${seconds(gap)} apart (were ${seconds(gapNow)}).`;
  }
  const who = moved.length === 1 ? moved[0] : now.a > now.b ? "A" : "B";
  const other = who === "A" ? "B" : "A";
  const apart = `the walks were ${seconds(gapNow)} apart, now ${seconds(gap)}`;
  if (gap < gapNow && gap <= CLOSE_S) return `${who} now reaches X about as fast as ${other}: ${apart}.`;
  return `${who} now reaches X in ${seconds(timeOf(after, who))} (was ${seconds(timeOf(now, who))}) and ${other} in ${seconds(timeOf(after, other))}: ${apart}.`;
}

// Enough digits that a share just out of the band never reads as 55.0%.
const percent = (share: number) => `${ratePercent(share)}%`;
const outOfBand = (rate: number | null): rate is number => rate !== null && (rate < FAIR_BAND[0] || rate > FAIR_BAND[1]);

/** The side a pooled share leans to with its percent, shared by the rule 12 chip and the Bots panel; null in the fair band. */
export function pooledLean(pooled: number | null | undefined): string | null {
  if (typeof pooled !== "number" || !outOfBand(pooled)) return null;
  return pooled > 0.5 ? `leans A, ${percent(pooled)}` : `leans B, ${percent(1 - pooled)}`;
}

/** A pooled share as the side ahead and its share ("A wins 67.2%", "B wins 60.0%"), rounded as the chip; null when not measured. */
export function overBoth(pooled: number | null | undefined): string | null {
  if (typeof pooled !== "number") return null;
  return pooled >= 0.5 ? `A wins ${percent(pooled)}` : `B wins ${percent(1 - pooled)}`;
}

/** Today's bots for the rule 12 chip: the side the pooled share leans to, else the share furthest from even. */
export function botsShare(today: Pick<TodayPlay, "normal" | "swapped" | "spawn_a_win_rate"> | null | undefined): string | null {
  if (!today) return null;
  const pooled = today.spawn_a_win_rate;
  const lean = pooledLean(pooled);
  if (lean) return `Bots: ${lean}`;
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

type Borderline = Pick<FixOption, "normal" | "swapped" | "borderline" | "spawn_a_win_rate" | "spawn_a_likely">;
const EDGE_EPS = 1e-9; // a range edge on 45% counts as holding it, as the backend's

/** All three shares of a card in the fair band, as the backend's `is_fair`. */
export function fairCard(option: Borderline): boolean {
  const rates = [option.normal?.a_win_rate ?? null, option.swapped?.a_win_rate ?? null, option.spawn_a_win_rate ?? null];
  return rates.every((rate) => rate !== null && !outOfBand(rate));
}

/** Hover for a borderline card whose likely range over both arrangements holds 45% or 55%, in the side the card names; else null. */
export function likelyTip(option: Borderline): string | null {
  const range = option.spawn_a_likely;
  const pooled = option.spawn_a_win_rate;
  if (!option.borderline || !range || typeof pooled !== "number") return null;
  if (!FAIR_BAND.some((edge) => range[0] - EDGE_EPS <= edge && edge <= range[1] + EDGE_EPS)) return null;
  const [lo, hi] = pooled >= 0.5 ? range : [1 - range[1], 1 - range[0]];
  const read = `${(lo * 100).toFixed(1)}–${(hi * 100).toFixed(1)}%`;
  return `Near the fair line: another bot test could read ${read}, so a small change may make it ${fairCard(option) ? "unfair" : "fair"}`;
}

/** Hover text for a fair card whose range holds a band edge; null when the card is not borderline. */
export function borderlineTip(option: Borderline): string | null {
  if (!option.borderline) return null;
  const likely = likelyTip(option);
  if (likely) return likely;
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

/** What a fix removes, as footprints to draw: a removed cover in full, the wall parts nothing new covers; moves, resizes and height changes remove nothing. */
export function removedPieces(
  before: Layout,
  after: Layout,
  actions: readonly FixAction[] = [],
): { covers: Point[][]; walls: Wall[] } {
  const diff = diffLayouts(before, after);
  return {
    covers: actions
      .filter((a) => a.action === "remove_cover" && typeof a.index === "number")
      .map((a) => before.covers[a.index as number]?.points as Point[] | undefined)
      .filter((points): points is Point[] => points !== undefined),
    walls: diff.removedWalls.flatMap((w) => uncoveredParts(w, diff.addedWalls)),
  };
}
