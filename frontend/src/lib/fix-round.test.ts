import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "vitest";
import type { FixRoundQuestion } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import fixture from "./fix-round.fixture.json";
import { costText, COST_TIP, diffLayouts, killsText, ruleInfo, ruleNames, ruleTip, sightLines, uncoveredParts } from "./fix-round";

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
