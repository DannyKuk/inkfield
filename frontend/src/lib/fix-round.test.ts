import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, test } from "vitest";
import type { FixRoundQuestion } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import type { Lane } from "./fix-round";
import fixture from "./fix-round.fixture.json";
import {
  borderlineTip,
  likelyTip,
  botsShare,
  overBoth,
  withBotsRule,
  ROUND_NAMES,
  roundLabel,
  roundTitle,
  cardLanes,
  costText,
  COST_TIP,
  diffLayouts,
  killsText,
  laneCaptions,
  labelSpot,
  pointAlong,
  walkEffect,
  walkLabel,
  ruleInfo,
  ruleNames,
  removedPieces,
  ruleTip,
  sightLines,
  uncoveredParts,
} from "./fix-round";

const base: Layout = {
  version: 1,
  size_m: [80, 60],
  walls: [
    { a: [0, 0], b: [10, 0] },
    { a: [10, 0], b: [10, 8] },
  ],
  covers: [{ points: [[20, 15], [24, 15], [24, 19], [20, 19]], height: "low" }],
  markers: { spawn_a: [18, 26], spawn_b: [47, 19], objective: [44, 29] },
};
const with_ = (over: Partial<Layout>): Layout => ({ ...base, ...over });
const empty = { moved: [], addedWalls: [], removedWalls: [], addedCovers: [], removedCovers: [] };

// Each row: what changed between the two maps, and what the diff reports.
test.each([
  ["nothing changed", base, empty],
  ["float noise is not a change", with_({ markers: { ...base.markers, spawn_a: [18.001, 26.004] } }), empty],
  [
    "spawn A moved",
    with_({ markers: { ...base.markers, spawn_a: [10, 30] } }),
    { ...empty, moved: [{ key: "spawn_a", from: [18, 26], to: [10, 30] }] },
  ],
  [
    "spawn B moved",
    with_({ markers: { ...base.markers, spawn_b: [47, 15] } }),
    { ...empty, moved: [{ key: "spawn_b", from: [47, 19], to: [47, 15] }] },
  ],
  [
    "X moved",
    with_({ markers: { ...base.markers, objective: [40, 29] } }),
    { ...empty, moved: [{ key: "objective", from: [44, 29], to: [40, 29] }] },
  ],
  [
    "a cover added",
    with_({ covers: [...base.covers, { points: [[30, 30], [33, 30], [33, 32]], height: "full" }] }),
    { ...empty, addedCovers: [{ points: [[30, 30], [33, 30], [33, 32]], height: "full" }] },
  ],
  ["a cover removed", with_({ covers: [] }), { ...empty, removedCovers: base.covers }],
  [
    "a cover made full height is one removed and one added",
    with_({ covers: [{ ...base.covers[0], height: "full" }] }),
    { ...empty, removedCovers: base.covers, addedCovers: [{ ...base.covers[0], height: "full" }] },
  ],
  [
    "the same cover listed from another corner is no change",
    with_({ covers: [{ points: [[24, 15], [24, 19], [20, 19], [20, 15]], height: "low" }] }),
    empty,
  ],
  [
    "a wall added",
    with_({ walls: [...base.walls, { a: [30, 0], b: [30, 9] }] }),
    { ...empty, addedWalls: [{ a: [30, 0], b: [30, 9] }] },
  ],
  [
    "a wall removed",
    with_({ walls: [base.walls[0]] }),
    { ...empty, removedWalls: [base.walls[1]] },
  ],
  [
    "a wall written the other way round is no change",
    with_({ walls: [{ a: [10, 0], b: [0, 0] }, base.walls[1]] }),
    empty,
  ],
  [
    "a wall moved is one removed and one added",
    with_({ walls: [base.walls[0], { a: [10, 0], b: [10, 12] }] }),
    { ...empty, removedWalls: [base.walls[1]], addedWalls: [{ a: [10, 0], b: [10, 12] }] },
  ],
])("diff: %s", (_name, after, expected) => {
  expect(diffLayouts(base, after)).toEqual(expected);
});

test("diff on the stub options: a spawn move, and an added cover", () => {
  const first = (fixture.round1 as unknown as FixRoundQuestion).options[0];
  const moved = diffLayouts(first.before, first.after);
  expect(moved.moved.map((m) => m.key)).toEqual(["spawn_b"]);
  expect(moved.addedCovers).toEqual([]);

  const cover = (fixture.round3 as unknown as FixRoundQuestion).options[0];
  const added = diffLayouts(cover.before, cover.after);
  expect(added.moved).toEqual([]);
  expect(added.addedCovers).toHaveLength(1);
});

test("rule names come from the check; the bots' goal is added; unknown ids stay plain", () => {
  const names = ruleNames(fixture.rules);
  expect(ruleTip(5, names)).toBe("Rule 5: X not visible from a spawn");
  expect(ruleTip(12, names)).toBe("Rule 12: Bots say fair");
  expect(ruleTip(99, names)).toBe("Rule 99");
  expect(ruleTip(5, ruleNames(null))).toBe("Rule 5");
});

test("rule info keeps the kind and the check's words; the bots' goal is a must rule", () => {
  const info = ruleInfo([{ id: 8, kind: "suggest", explanation: "A long line." }]);
  expect(info.get(8)).toEqual({ kind: "suggest", explanation: "A long line." });
  expect(info.get(12)?.kind).toBe("must");
  expect(ruleInfo(null).has(8)).toBe(false);
});

test("only rule 8 gives a sight line, and only when a fix is for it", () => {
  const rules = [
    { id: 8, location: [[1, 2], [30, 4]] as [number, number][] },
    { id: 5, location: [[1, 2], [3, 4]] as [number, number][] },
  ];
  expect(sightLines([8], rules)).toEqual([[[1, 2], [30, 4]]]);
  expect(sightLines([5], rules)).toEqual([]);
  expect(sightLines([8], null)).toEqual([]);
});

const LANES = [
  { rule: 2, kind: "sight", points: [[5, 15], [35, 15]], options: ["option_1"] },
  { rule: 5, kind: "sight", points: [[5, 15], [20, 25]], options: ["option_1", "option_2"] },
  { rule: 5, kind: "sight", points: [[35, 15], [20, 25]], options: ["option_1", "option_2"] },
  { rule: 11, kind: "walk", points: [[5, 15], [8, 20], [20, 25]], options: ["option_2"] },
];

test("a card draws the question's lines of the rules it clears, and no other card's", () => {
  const one = cardLanes({ id: "option_1", fixes: [2, 5] }, LANES, null);
  expect(one.map((lane) => lane.rule)).toEqual([2, 5, 5]);
  expect(one[0]).toEqual({ rule: 2, kind: "sight", points: [[5, 15], [35, 15]] });
  const two = cardLanes({ id: "option_2", fixes: [5] }, LANES, null);
  expect(two.map((lane) => [lane.rule, lane.kind, lane.points.length])).toEqual([[5, "sight", 2], [5, "sight", 2], [11, "walk", 3]]);
  expect(cardLanes({ id: "option_3", fixes: [] }, LANES, null)).toEqual([]);
});

test("a malformed line is left out; a question without lines falls back to the check's rule 8", () => {
  const broken = [{ rule: 2, kind: "sight", points: [[5, 15]], options: ["o"] }, { rule: 5, kind: "beam", points: [[0, 0], [1, 1]], options: ["o"] }, null];
  expect(cardLanes({ id: "o", fixes: [2] }, broken, null)).toEqual([]);
  const rules = [{ id: 8, location: [[1, 2], [30, 4]] as [number, number][] }];
  expect(cardLanes({ id: "o", fixes: [8] }, undefined, rules)).toEqual([{ rule: 8, kind: "sight", points: [[1, 2], [30, 4]] }]);
  expect(cardLanes({ id: "o", fixes: [8] }, [], rules)).toEqual([]); // the question says: none
});

test("each rule drawn gets one caption, in the order of its lines", () => {
  const lanes = cardLanes({ id: "option_2", fixes: [] }, LANES, null);
  expect(laneCaptions(lanes)).toEqual([
    "The dashed line is where a spawn sees X.",
    "The dotted lines are the walks to X this fix evens out.",
  ]);
  expect(laneCaptions([{ rule: 8, kind: "sight", points: [[0, 0], [1, 1]] }])).toEqual(["The dashed line is the long sight line this fix blocks."]);
  expect(laneCaptions([])).toEqual([]);
});

const walk = (spawn: "A" | "B", timeS: number, phase?: "after") => ({
  rule: 11,
  kind: "walk" as const,
  points: [[0, 0], [10, 0]] as [number, number][],
  spawn,
  lengthM: timeS * 5,
  timeS,
  ...(phase ? { phase } : {}),
});

test("a walk keeps its spawn, metres, seconds and map when the question sends them", () => {
  const sent = [
    { rule: 11, kind: "walk", points: [[0, 0], [10, 0]], options: ["o"], spawn: "B", length_m: 40.6, time_s: 8.1, phase: "after" },
    { rule: 11, kind: "walk", points: [[0, 0], [10, 0]], options: ["o"], spawn: null, length_m: null, time_s: null, phase: null },
  ];
  expect(cardLanes({ id: "o", fixes: [] }, sent, null)).toEqual([
    { rule: 11, kind: "walk", points: [[0, 0], [10, 0]], spawn: "B", lengthM: 40.6, timeS: 8.1, phase: "after" },
    { rule: 11, kind: "walk", points: [[0, 0], [10, 0]] },
  ]);
});

test("Now and After each get their own captions and lines", () => {
  const lanes = [walk("A", 6), walk("B", 8), walk("A", 6, "after"), walk("B", 6.2, "after")];
  expect(laneCaptions(lanes, "before")).toEqual(["The dotted lines are the walks to X this fix evens out."]);
  expect(laneCaptions(lanes, "after")).toEqual(["The dotted lines are the walks to X after this fix."]);
  expect(laneCaptions([walk("A", 6)], "after")).toEqual([]);
});

test("a walk is labelled with its spawn, metres and seconds", () => {
  expect(walkLabel(walk("B", 8))).toBe("B 40.0 m, 8.0 s");
  expect(walkLabel({ rule: 8, kind: "sight", points: [[0, 0], [1, 1]] })).toBe("");
  expect(walkLabel({ rule: 11, kind: "walk", points: [[0, 0], [1, 1]] })).toBe("");
});

test("a point along a bent line", () => {
  const line: [number, number][] = [[0, 0], [10, 0], [10, 10]];
  expect(pointAlong(line, 0)).toEqual([0, 0]);
  expect(pointAlong(line, 0.5)).toEqual([10, 0]);
  expect(pointAlong(line, 0.75)).toEqual([10, 5]);
  expect(pointAlong(line, 1)).toEqual([10, 10]);
});

test("a label moves along its walk off a marker and off the label already placed", () => {
  const line: [number, number][] = [[0, 10], [40, 10]];
  const free = labelSpot(line, "A 31.2 m, 6.2 s", 2, -1, [], [], [40, 20]);
  expect(free.at).toEqual([20, 8.2]); // halfway, above, with nothing in the way
  const marker = { at: [20, 8] as [number, number], radius: 3 };
  const moved = labelSpot(line, "A 31.2 m, 6.2 s", 2, -1, [marker], [], [40, 20]);
  expect(moved.at).not.toEqual(free.at);
  const clear = Math.hypot(20 - Math.min(Math.max(20, moved.box[0]), moved.box[2]), 8 - Math.min(Math.max(8, moved.box[1]), moved.box[3]));
  expect(clear).toBeGreaterThanOrEqual(3);
  const second = labelSpot(line, "B 40.6 m, 8.1 s", 2, -1, [], [free.box], [40, 20]);
  expect(second.box[0] >= free.box[2] || second.box[2] <= free.box[0] || second.box[1] >= free.box[3] || second.box[3] <= free.box[1]).toBe(true);
});

test("the effect line says who now reaches X about as fast as the other, with the gap before and after", () => {
  const lanes = [walk("A", 6.2), walk("B", 8.1), walk("A", 6.2, "after"), walk("B", 6.4, "after")];
  expect(walkEffect(lanes)).toBe("B now reaches X about as fast as A: the walks were 1.9 s apart, now 0.2 s.");
  const flipped = [walk("A", 8.1), walk("B", 6.2), walk("A", 6.4, "after"), walk("B", 6.2, "after")];
  expect(walkEffect(flipped)).toMatch(/^A now reaches X about as fast as B/);
  expect(walkEffect([walk("A", 6.2), walk("B", 8.1)])).toBeNull(); // no walks after
  expect(walkEffect([])).toBeNull();
});

test("the effect line names the spawn the card moved, also when it is the faster one", () => {
  const fastMoves = [walk("A", 5.9), walk("B", 5.1), walk("A", 5.9, "after"), walk("B", 5.7, "after")];
  expect(walkEffect(fastMoves)).toBe("B now reaches X about as fast as A: the walks were 0.8 s apart, now 0.2 s.");
  const both = [walk("A", 8.1), walk("B", 6.2), walk("A", 6.6, "after"), walk("B", 6.4, "after")];
  expect(walkEffect(both)).toMatch(/^A now reaches X about as fast as B/); // both moved: the slower one
});

test("the effect line gives both times when the gap grew or stayed large, and nothing when they were equal", () => {
  const grew = [walk("A", 5.9), walk("B", 4.9), walk("A", 5.9, "after"), walk("B", 4.4, "after")];
  expect(walkEffect(grew)).toBe("B now reaches X in 4.4 s (was 4.9 s) and A in 5.9 s: the walks were 1.0 s apart, now 1.5 s.");
  expect(walkEffect(grew)).not.toMatch(/about as fast/);
  const shrankNotClose = [walk("A", 9), walk("B", 5), walk("A", 7, "after"), walk("B", 5, "after")];
  expect(walkEffect(shrankNotClose)).toBe("A now reaches X in 7.0 s (was 9.0 s) and B in 5.0 s: the walks were 4.0 s apart, now 2.0 s.");
  expect(walkEffect([walk("A", 6), walk("B", 6), walk("A", 6, "after"), walk("B", 7, "after")])).toBeNull(); // equal now
});

const partial = (spawn: "A" | "B", timeS: number) => ({ ...walk(spawn, timeS, "after"), clears: false });

test("a card that narrows the gap without clearing rule 11 says which walk got shorter and how far apart they still are", () => {
  const lanes = [walk("A", 5.9), walk("B", 7.6), partial("A", 5.9), partial("B", 6.8)];
  expect(walkEffect(lanes)).toBe("B's walk is 0.8 s shorter; the walks are still 0.9 s apart.");
  const aLonger = [walk("A", 4), walk("B", 7), partial("A", 5), partial("B", 7)];
  expect(walkEffect(aLonger)).toBe("A's walk is 1.0 s longer; the walks are still 2.0 s apart.");
  const both = [walk("A", 4), walk("B", 8), partial("A", 5), partial("B", 7.5)];
  expect(walkEffect(both)).toBe("A's walk is 1.0 s longer and B's is 0.5 s shorter; the walks are still 2.5 s apart.");
});

test("a card that moves rule 11's number says what changed in seconds and gives the number before and after", () => {
  const pct = (lane: Lane, gapPct: number): Lane => ({ ...lane, gapPct, limitPct: 10 });
  const lanes = [
    pct(walk("A", 2.4), 61.3),
    pct(walk("B", 6.2), 61.3),
    pct({ ...walk("A", 2.9, "after"), clears: false }, 56.5),
    pct({ ...walk("B", 6.7, "after"), clears: false }, 56.5),
  ];
  expect(walkEffect(lanes)).toBe(
    "A's walk is 0.5 s longer and B's is 0.5 s longer; the walks now differ by 56.5% of the slower one (was 61.3%, limit 10.0%).",
  );
  const narrower = [pct(walk("A", 5.9), 22.4), pct(walk("B", 7.6), 22.4), pct(partial("A", 5.9), 11.8), pct(partial("B", 6.8), 11.8)];
  expect(walkEffect(narrower)).toBe("B's walk is 0.8 s shorter; the walks now differ by 11.8% of the slower one (was 22.4%, limit 10.0%).");
});

test("a walk's rule 11 number survives the question", () => {
  const sent = [{ rule: 11, kind: "walk", points: [[0, 0], [10, 0]], options: ["o"], spawn: "B", length_m: 40, time_s: 8, phase: "now", gap_pct: 61.3, limit_pct: 10 }];
  expect(cardLanes({ id: "o", fixes: [] }, sent, null)[0]).toMatchObject({ gapPct: 61.3, limitPct: 10 });
});

test("a card that widens the gap says so with both gaps", () => {
  const lanes = [walk("A", 5), walk("B", 7), partial("A", 4), partial("B", 7)];
  expect(walkEffect(lanes)).toBe("A's walk is 1.0 s shorter; the walks are now 3.0 s apart (were 2.0 s).");
});

test("a card that leaves the gap where it was has no effect line, and one that clears keeps the old wording", () => {
  expect(walkEffect([walk("A", 5), walk("B", 7), partial("A", 5.2), partial("B", 7.2)])).toBeNull();
  const clears = { ...walk("B", 6.4, "after"), clears: true };
  expect(walkEffect([walk("A", 6.2), walk("B", 8.1), walk("A", 6.2, "after"), clears])).toBe(
    "B now reaches X about as fast as A: the walks were 1.9 s apart, now 0.2 s.",
  );
});

test("a card that only moves the walks says the lines are walks it changes, not evens out", () => {
  const lanes = [walk("A", 5.9), walk("B", 7.6), partial("A", 5.9), partial("B", 6.8)];
  expect(laneCaptions(lanes, "before")).toEqual(["The dotted lines are the walks to X this fix changes."]);
  expect(laneCaptions(lanes, "after")).toEqual(["The dotted lines are the walks to X after this fix."]);
});

test("a walk's clears flag survives the question", () => {
  const sent = [{ rule: 11, kind: "walk", points: [[0, 0], [10, 0]], options: ["o"], spawn: "B", length_m: 40, time_s: 8, phase: "after", clears: false }];
  expect(cardLanes({ id: "o", fixes: [] }, sent, null)[0]).toMatchObject({ phase: "after", clears: false });
});

const side = (rate: number | null) => ({ a_win_rate: rate, a_win_ci95: null });

test.each([
  ["pooled leans to A", { normal: side(0.7), swapped: side(0.32), spawn_a_win_rate: 0.69 }, "Bots: leans A, 69.0%"],
  ["pooled leans to B: B's share", { normal: side(0.3), swapped: side(0.7), spawn_a_win_rate: 0.3 }, "Bots: leans B, 70.0%"],
  ["pooled fair, team A wins both ways", { normal: side(0.6), swapped: side(0.58), spawn_a_win_rate: 0.51 }, "Bots: team A wins 60.0%"],
  ["just out of the band keeps its digits", { normal: side(0.5), swapped: side(0.5), spawn_a_win_rate: 0.5504 }, "Bots: leans A, 55.04%"],
  ["nothing measured", { normal: side(null), swapped: side(null), spawn_a_win_rate: null }, "Bots: not measured"],
  ["fair", { normal: side(0.5), swapped: side(0.52), spawn_a_win_rate: 0.51 }, null],
  ["one arrangement undecided", { normal: side(0.5), swapped: side(null), spawn_a_win_rate: 0.5 }, "Bots: not measured with sides swapped"],
  ["the other undecided", { normal: side(null), swapped: side(0.5), spawn_a_win_rate: 0.5 }, "Bots: not measured as laid out"],
  ["one undecided, the other unfair", { normal: side(null), swapped: side(0.62), spawn_a_win_rate: 0.52 }, "Bots: team A wins 62.0%"],
])("the rule 12 chip's numbers: %s", (_, today, text) => {
  expect(botsShare(today)).toBe(text);
});

test.each([
  ["leans A, as the chip", 0.6721, "A wins 67.2%"],
  ["still A, fairer", 0.6255, "A wins 62.5%"],
  ["leans B: B's share, as the chip", 0.4, "B wins 60.0%"],
  ["fair, on B's side", 0.48, "B wins 52.0%"],
  ["even", 0.5, "A wins 50.0%"],
  ["just out of the band keeps the digits that show it", 0.55004, "A wins 55.004%"],
])("over both arrangements: %s", (_, pooled, text) => {
  expect(overBoth(pooled)).toBe(text);
});

test("over both arrangements is null when not measured", () => {
  expect(overBoth(null)).toBeNull();
  expect(overBoth(undefined)).toBeNull();
});

test("no today, no numbers on the rule 12 chip", () => {
  expect(botsShare(undefined)).toBeNull();
  expect(botsShare(null)).toBeNull();
});

test("the cost shows at most two decimals and no trailing zeros", () => {
  expect(costText(2)).toBe("2");
  expect(costText(2.25)).toBe("2.25");
  expect(costText(2.3939514267574)).toBe("2.39");
  expect(costText(1.5)).toBe("1.5");
  expect(costText(4.999)).toBe("5");
});

const wall = { a: [10, 0] as [number, number], b: [10, 20] as [number, number] };
const withWalls = (walls: Layout["walls"]): Layout => ({ ...base, walls: [base.walls[0], ...walls] });

test("diff: an opened gap is the wall removed and its two pieces added", () => {
  const pieces = [{ a: [10, 0], b: [10, 8] }, { a: [10, 11], b: [10, 20] }] as Layout["walls"];
  const d = diffLayouts(withWalls([wall]), withWalls(pieces));
  expect(d.removedWalls).toEqual([wall]);
  expect(d.addedWalls).toEqual(pieces);
});

test("diff: a shortened wall is the wall removed and the shorter one added", () => {
  const shorter = { a: [10, 0], b: [10, 15] } as Layout["walls"][number];
  const d = diffLayouts(withWalls([wall]), withWalls([shorter]));
  expect(d.removedWalls).toEqual([wall]);
  expect(d.addedWalls).toEqual([shorter]);
});

test("uncovered parts: an opened gap is what the pieces leave", () => {
  const pieces = [{ a: [10, 0], b: [10, 8] }, { a: [10, 11], b: [10, 20] }] as Layout["walls"];
  const parts = uncoveredParts(wall, pieces);
  expect(parts).toHaveLength(1);
  expect(parts[0].a[1]).toBeCloseTo(8);
  expect(parts[0].b[1]).toBeCloseTo(11);
});

test("uncovered parts: a shortened wall leaves its lost end; a piece drawn the other way round counts too", () => {
  const parts = uncoveredParts(wall, [{ a: [10, 15], b: [10, 0] }]);
  expect(parts).toHaveLength(1);
  expect(parts[0].a[1]).toBeCloseTo(15);
  expect(parts[0].b[1]).toBeCloseTo(20);
});

test("uncovered parts: walls off the line are ignored, and a fully covered wall leaves nothing", () => {
  expect(uncoveredParts(wall, [{ a: [30, 0], b: [30, 20] }])).toEqual([wall]);
  expect(uncoveredParts(wall, [wall])).toEqual([]);
});

test("kills near X is a whole percent, or says it was not measured", () => {
  expect(killsText(0.384)).toBe("38%");
  expect(killsText(null)).toBe("not measured");
});

test("the change-cost hover quotes the base costs of the fix-round config", () => {
  const toml = readFileSync(path.join(__dirname, "../../../config/fix_rounds.toml"), "utf8");
  const cost = toml.slice(toml.indexOf("[cost]"), toml.indexOf("[add_cover]"));
  const value = (key: string) => Number(new RegExp(`^${key} = ([0-9.]+)`, "m").exec(cost)![1]);
  const span = (keys: string[]) => {
    const all = keys.map(value);
    return `${Math.min(...all)} to ${Math.max(...all)}`;
  };
  const cover = span(["add_cover_low", "add_cover_full", "move_cover", "resize_cover", "set_cover_height", "remove_cover"]);
  const wall = span(["add_wall", "shorten_wall", "open_gap", "remove_wall"]);
  expect(COST_TIP).toContain(`spawn ${value("move_spawn")}, X ${value("move_objective")}, cover ${cover}, wall ${wall}.`);
  expect(COST_TIP).toContain(`adds 1 for every ${value("metres_per_point")} m moved`);
});

const edge = (rate: number, ci: [number, number], borderline = false) => ({ a_win_rate: rate, a_win_ci95: ci, borderline });

test("the rule 12 chip's borderline hover names the share that could flip", () => {
  const swapped = edge(0.462, [0.447, 0.478], true);
  expect(borderlineTip({ normal: edge(0.52, [0.505, 0.535]), swapped, borderline: true })).toBe(
    "Fair on this test, but sides swapped could be 44.7%: another playtest may say unfair",
  );
  const normal = edge(0.542, [0.526, 0.557], true);
  expect(borderlineTip({ normal, swapped: edge(0.5, [0.485, 0.515]), borderline: true })).toBe(
    "Fair on this test, but as laid out could be 55.7%: another playtest may say unfair",
  );
});

test("a card borderline by its likely range says the range, in the side the card names", () => {
  const clear = edge(0.53, [0.515, 0.545]);
  // Fair under it: 54.0% (52.5-55.5), bars clear of the edges.
  const fair = { normal: clear, swapped: edge(0.5, [0.485, 0.515]), spawn_a_win_rate: 0.54, spawn_a_likely: [0.525, 0.555] as [number, number], borderline: true };
  expect(likelyTip(fair)).toBe("Near the fair line: another bot test could read 52.5–55.5%, so a small change may make it unfair");
  expect(borderlineTip(fair)).toBe(likelyTip(fair));
  // Unfair under it (v3): 55.8% (52.4-59.2).
  const v3 = { normal: edge(0.57, [0.555, 0.585]), swapped: edge(0.44, [0.425, 0.455]), spawn_a_win_rate: 0.558, spawn_a_likely: [0.524, 0.592] as [number, number], borderline: true };
  expect(likelyTip(v3)).toBe("Near the fair line: another bot test could read 52.4–59.2%, so a small change may make it fair");
  // A share leaning B reads as B's.
  const leansB = { ...v3, spawn_a_win_rate: 0.442, spawn_a_likely: [0.408, 0.476] as [number, number] };
  expect(likelyTip(leansB)).toBe("Near the fair line: another bot test could read 52.4–59.2%, so a small change may make it fair");
  // A range clear of the edges, or no range (older runs): the bars decide.
  expect(likelyTip({ ...fair, spawn_a_likely: [0.515, 0.545] })).toBeNull();
  expect(likelyTip({ ...fair, spawn_a_likely: undefined })).toBeNull();
  expect(likelyTip({ ...fair, borderline: false })).toBeNull();
});

test("no borderline hover for a clear card or an older question", () => {
  const clear = edge(0.5, [0.485, 0.515]);
  expect(borderlineTip({ normal: clear, swapped: clear, borderline: false })).toBeNull();
  expect(borderlineTip({ normal: clear, swapped: clear })).toBeNull();
});

test("rule 12 joins the rules as a failing must rule when the bots find the map unfair", () => {
  const unfair = { fair: false, normal: { a_win_rate: 0.62 }, swapped: { a_win_rate: 0.6 }, spawn_a_win_rate: 0.61 } as never;
  const fair = { fair: true, normal: { a_win_rate: 0.5 }, swapped: { a_win_rate: 0.5 }, spawn_a_win_rate: 0.5 } as never;
  const listed = withBotsRule([], unfair);
  expect(listed).toHaveLength(1);
  expect(listed[0]).toMatchObject({ id: 12, kind: "must", passed: false });
  expect(listed[0].explanation).toContain("leans A");
  expect(withBotsRule([], fair)).toEqual([]);
  expect(withBotsRule([], null)).toEqual([]);
});

test("each round has one name, in the loading title too", async () => {
  const { KIND_NAME } = await import("@/lib/fix-progress");
  expect(KIND_NAME).toBe(ROUND_NAMES);
  expect(ROUND_NAMES.obstacles).toBe("Obstacles");
});

test("rounds past the normal four read as extra rounds", () => {
  expect(roundTitle(2, 4, "objective")).toBe("Fix round 2 of 4: Objective");
  expect(roundTitle(5, 4, "suggestions")).toBe("Extra round 1: Suggestions");
  expect(roundTitle(6, 4, null)).toBe("Extra round 2");
  expect([roundLabel(4), roundLabel(6)]).toEqual(["Round 4", "Extra 2"]);
});

test("the rule 12 explanation says borderline when the failing play is", () => {
  const near = { fair: false, borderline: true, normal: { a_win_rate: 0.52 }, swapped: { a_win_rate: 0.449 }, spawn_a_win_rate: 0.485 } as never;
  expect(withBotsRule([], near)[0].explanation).toContain("(borderline)");
});

test("removed pieces: a removed cover and the cut part of a wall, nothing for what stays", () => {
  const gone = removedPieces(base, with_({ covers: [], walls: [{ a: [0, 0], b: [10, 0] }, { a: [10, 0], b: [10, 3] }] }), [{ action: "remove_cover", index: 0 }]);
  expect(gone.covers).toEqual([base.covers[0].points]);
  expect(gone.walls).toHaveLength(1);
  expect(gone.walls[0].a[1]).toBeCloseTo(3);
  expect(gone.walls[0].b[1]).toBeCloseTo(8);
  expect(removedPieces(base, base)).toEqual({ covers: [], walls: [] });
});

describe("removed pieces by kind of change", () => {
  const rect = (x0: number, y0: number, x1: number, y1: number) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
  const cover = (points: number[][], height = "low") => ({ points, height }) as unknown as Layout["covers"][number];
  const was = with_({ covers: [cover(rect(20, 15, 24, 19))] });

  test("remove_cover draws the whole outline, also inside the crook of another cover", () => {
    const ell = cover([[10, 10], [30, 10], [30, 14], [14, 14], [14, 30], [10, 30]]);
    const inCrook = cover(rect(18, 18, 22, 22));
    const before = with_({ covers: [ell, inCrook] });
    const gone = removedPieces(before, with_({ covers: [ell] }), [{ action: "remove_cover", index: 1 }]);
    expect(gone.covers).toEqual([inCrook.points]);
  });

  test.each([
    ["shrink", { action: "resize_cover", index: 0, factor: 0.5 }, rect(21, 16, 23, 18), "low"],
    ["grow", { action: "resize_cover", index: 0, factor: 1.5 }, rect(19, 14, 25, 20), "low"],
    ["move", { action: "move_cover", index: 0, by: [2, 0] }, rect(22, 15, 26, 19), "low"],
    ["height", { action: "set_cover_height", index: 0, height: "full" }, rect(20, 15, 24, 19), "full"],
  ])("%s shows no red", (_name, action, points, height) => {
    expect(removedPieces(was, with_({ covers: [cover(points, height)] }), [action]).covers).toEqual([]);
  });

  test("walls: a cut leaves the removed span, a gap stays open", () => {
    const wall = { a: [10, 0], b: [10, 20] } as Layout["walls"][number];
    const pieces = [{ a: [10, 0], b: [10, 8] }, { a: [10, 11], b: [10, 20] }] as Layout["walls"];
    const gone = removedPieces(with_({ walls: [wall] }), with_({ walls: pieces }), [{ action: "open_gap", index: 0 }]);
    expect(gone.walls).toHaveLength(1);
    expect(gone.walls[0].a[1]).toBeCloseTo(8);
    expect(gone.walls[0].b[1]).toBeCloseTo(11);
  });
});
