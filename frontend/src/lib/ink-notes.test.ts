import { expect, test } from "vitest";
import { inkDots, inkNoteLines } from "./ink-notes";
import type { RuleResult } from "./api";

const rule = (id: number, over: Partial<RuleResult> = {}): RuleResult => ({
  id,
  name: `Rule ${id} name`,
  kind: "must",
  passed: false,
  value: 1,
  threshold: 2,
  unit: "m",
  explanation: "",
  location: [[10, 10]],
  ...over,
});

const SIZE: [number, number] = [80, 60];

test("a failed rule with a place gets a line, named for the rule", () => {
  expect(inkNoteLines([rule(3, { location: [[12, 8]] })])).toEqual([{ id: 3, text: "3. Rule 3 name", kind: "must" }]);
});

test("passing rules and rules with no place (so no dot) get none", () => {
  expect(inkNoteLines([rule(1, { passed: true }), rule(2, { location: [] })])).toEqual([]);
  expect(inkNoteLines(undefined)).toEqual([]);
});

// The paper sketch's failing rules and where they stand (from its rule check).
const PAPER = [
  rule(1, { location: [[18.1, 25.9], [46.7, 18.7]] }),
  rule(2, { location: [[18.1, 25.9], [46.7, 18.7]] }),
  rule(3, { location: [[18.1, 25.9], [46.75, 18.75]] }),
  rule(4, { kind: "suggest", location: [[44.3, 29.6]] }),
  rule(5, { location: [[44.3, 29.6], [46.7, 18.7]] }),
  rule(8, { kind: "suggest", location: [[18.25, 25.75], [61.95, 48.17]] }),
  rule(9, { location: [[61.2, 17.4]] }),
  rule(11, { kind: "suggest", location: [[18.1, 25.9], [46.7, 18.7], [44.3, 29.6]] }),
  rule(6, { passed: true, location: [[18.1, 25.9]] }),
];

test("on the paper sketch the list has one line per failed rule, musts first, then by number", () => {
  const lines = inkNoteLines(PAPER);
  expect(lines.map((l) => [l.id, l.kind])).toEqual([
    [1, "must"],
    [2, "must"],
    [3, "must"],
    [5, "must"],
    [9, "must"],
    [4, "suggest"],
    [8, "suggest"],
    [11, "suggest"],
  ]);
});

test("each failed rule has a dot at its own spot, where the 2D map puts its badge", () => {
  const dots = inkDots(
    [
      rule(1, { location: [[10, 10], [30, 20]] }),
      rule(2, { kind: "suggest", location: [[50, 40]] }),
      rule(5, { location: [[5, 50], [20, 50], [35, 50]] }),
      rule(6, { passed: true }),
      rule(7, { location: [] }),
    ],
    SIZE,
  );
  expect(dots.map((d) => d.id).sort()).toEqual([1, 2, 5, 5, 5]);
  const at = (id: number) => dots.filter((d) => d.id === id).map((d) => [d.x, d.y]);
  expect(at(1)).toEqual([[20, 15]]);
  expect(at(2)).toEqual([[50, 40]]);
  expect(at(5)).toEqual([[5, 50], [20, 50], [35, 50]]);
  expect(dots.find((d) => d.id === 2)!.kind).toBe("suggest");
  expect(new Set(dots.map((d) => d.key)).size).toBe(dots.length);
});

test("on the paper sketch every failed rule has a dot, rule 4 at X and rule 9 at the right edge", () => {
  const dots = inkDots(PAPER, SIZE);
  expect([...new Set(dots.map((d) => d.id))].sort((a, b) => a - b)).toEqual([1, 2, 3, 4, 5, 8, 9, 11]);
  const four = dots.find((d) => d.id === 4)!;
  const nine = dots.find((d) => d.id === 9)!;
  expect(Math.hypot(four.x - 44.3, four.y - 29.6)).toBeLessThan(2.5);
  expect(Math.hypot(nine.x - 61.2, nine.y - 17.4)).toBeLessThan(2.5);
});
