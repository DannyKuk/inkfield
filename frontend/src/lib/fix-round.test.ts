import { expect, test } from "vitest";
import type { FixRoundQuestion } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import fixture from "./fix-round.fixture.json";
import { diffLayouts, killsText, ruleNames, ruleTip, stillFailing } from "./fix-round";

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

test("the still-failing line reads for one, two and three rules", () => {
  expect(stillFailing([])).toBe("");
  expect(stillFailing([5])).toBe("Rule 5 still fails");
  expect(stillFailing([3, 12])).toBe("Rules 3 and 12 still fail");
  expect(stillFailing([2, 5, 12])).toBe("Rules 2, 5 and 12 still fail");
});

test("kills near X is a whole percent, or says it was not measured", () => {
  expect(killsText(0.384)).toBe("38%");
  expect(killsText(null)).toBe("not measured");
});
