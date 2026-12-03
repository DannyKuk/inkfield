import { expect, test } from "vitest";
import { CHIP_WIDTH_PX, inkDots, inkNotes, metresPerPixel, noteHeightM } from "./ink-notes";
import type { Point, RuleResult } from "./api";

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
const ids = (notes: ReturnType<typeof inkNotes>) => notes.map((n) => n.lines.map((l) => l.id));

test("a failed rule with a place gets a note on it, named for the rule", () => {
  const [note] = inkNotes([rule(3, { location: [[12, 8]] })], SIZE);
  expect(note.lines).toEqual([{ id: 3, text: "3. Rule 3 name", kind: "must" }]);
  expect([note.x, note.y]).toEqual([12, 8]);
});

test("passing rules and rules with no place get none", () => {
  expect(inkNotes([rule(1, { passed: true }), rule(2, { location: [] })], SIZE)).toEqual([]);
  expect(inkNotes(undefined, SIZE)).toEqual([]);
});

test("two points: the note stands between them; more: on the first; always inside the map", () => {
  const [between] = inkNotes([rule(1, { location: [[10, 10], [30, 20]] })], SIZE);
  expect([between.x, between.y]).toEqual([20, 15]);
  const location: Point[] = [[5, 5], [30, 20], [50, 30]];
  const [first] = inkNotes([rule(11, { location })], SIZE);
  expect([first.x, first.y]).toEqual([5, 5]);
  const [clamped] = inkNotes([rule(2, { location: [[-3, 99]] })], SIZE);
  expect([clamped.x, clamped.y]).toEqual([0, 60]);
});

test("chips that would sit on each other share one note, with a line per rule, musts first, at the middle of their spots", () => {
  const [note, ...rest] = inkNotes(
    [rule(4, { kind: "suggest", location: [[22, 20]] }), rule(1, { location: [[10, 20]] }), rule(2, { location: [[10, 20]] })],
    SIZE,
  );
  expect(rest).toEqual([]);
  expect(note.lines.map((l) => [l.id, l.kind])).toEqual([[1, "must"], [2, "must"], [4, "suggest"]]);
  expect(note.x).toBeCloseTo(14);
  expect(note.y).toBeCloseTo(20);
});

test("chips that are clear of each other keep their own notes", () => {
  const notes = inkNotes([rule(1, { location: [[5, 50]] }), rule(2, { location: [[75, 50]] }), rule(3, { location: [[5, 4]] })], SIZE);
  expect(ids(notes).sort()).toEqual([[1], [2], [3]]);
});

test("a chip's footprint comes from its size on screen at the default view", () => {
  const widthM = CHIP_WIDTH_PX * metresPerPixel(SIZE);
  expect(widthM).toBeGreaterThan(20);
  expect(widthM).toBeLessThan(80);
  // just under the footprint apart on the same row: merged; just over: apart
  const closer = inkNotes([rule(1, { location: [[5, 30]] }), rule(2, { location: [[5 + widthM - 1, 30]] })], SIZE);
  expect(closer).toHaveLength(1);
  const apart = inkNotes([rule(1, { location: [[2, 30]] }), rule(2, { location: [[2 + widthM + 1, 30]] })], SIZE);
  expect(apart).toHaveLength(2);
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

test("on the paper sketch every failed rule is on exactly one note, and no two notes overlap", () => {
  const notes = inkNotes(PAPER, SIZE);
  const shown = notes.flatMap((n) => n.lines.map((l) => l.id)).sort((a, b) => a - b);
  expect(shown).toEqual([1, 2, 3, 4, 5, 8, 9, 11]);
  expect(shown).not.toContain(6);
  const widthM = CHIP_WIDTH_PX * metresPerPixel(SIZE);
  for (const a of notes) {
    for (const b of notes) {
      if (a === b) continue;
      const aside = Math.abs(a.x - b.x) >= widthM;
      const spansMeet = a.y - noteHeightM(a.lines.length, SIZE) < b.y && b.y - noteHeightM(b.lines.length, SIZE) < a.y;
      expect(aside || !spansMeet).toBe(true);
    }
  }
});

test("a chip's lines read as the sheet does after any merges: musts first, then by number", () => {
  // Rule 1 meets suggestion 3 first; rule 2 is too far from 1 alone but meets their merged note: 1, 3, 2 in merge order.
  const merged = inkNotes(
    [
      rule(1, { location: [[30, 40]] }),
      rule(2, { location: [[30, 29.5]] }),
      rule(3, { kind: "suggest", location: [[30, 31]] }),
    ],
    SIZE,
  );
  expect(merged).toHaveLength(1);
  expect(merged[0].lines.map((l) => [l.id, l.kind])).toEqual([[1, "must"], [2, "must"], [3, "suggest"]]);
  expect(merged[0].key).toBe("1-2-3");
});

test("lines are sorted on any layout of rules, not only on this one", () => {
  let seed = 7;
  const next = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  for (let round = 0; round < 200; round++) {
    const rules = Array.from({ length: 2 + Math.floor(next() * 9) }, (_, i) =>
      rule(i + 1, { kind: next() < 0.5 ? "must" : "suggest", location: [[next() * SIZE[0], next() * SIZE[1]]] }),
    );
    for (const note of inkNotes(rules, SIZE)) {
      const order = note.lines.map((l) => [l.kind === "must" ? 0 : 1, l.id]);
      expect(order).toEqual([...order].sort((a, b) => a[0] - b[0] || a[1] - b[1]));
    }
  }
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

test("on the paper sketch every failed rule has a dot, rule 4 at X and rule 9 at the right edge, even where the chip does not stand", () => {
  const dots = inkDots(PAPER, SIZE);
  expect([...new Set(dots.map((d) => d.id))].sort((a, b) => a - b)).toEqual([1, 2, 3, 4, 5, 8, 9, 11]);
  const four = dots.find((d) => d.id === 4)!;
  const nine = dots.find((d) => d.id === 9)!;
  expect(Math.hypot(four.x - 44.3, four.y - 29.6)).toBeLessThan(2.5);
  expect(Math.hypot(nine.x - 61.2, nine.y - 17.4)).toBeLessThan(2.5);
  // the merged chip stands elsewhere: its average spot is not the spot of rule 9
  const chip = inkNotes(PAPER, SIZE).find((n) => n.lines.some((l) => l.id === 9))!;
  expect(Math.hypot(chip.x - 61.2, chip.y - 17.4)).toBeGreaterThan(5);
});
