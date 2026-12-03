import { expect, test } from "vitest";
import { inkNotes } from "./ink-notes";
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

const SIZE: [number, number] = [60, 40];

test("a failed rule with a place gets a note on it, named for the rule", () => {
  const [note] = inkNotes([rule(3, { location: [[12, 8]] })], SIZE);
  expect(note).toMatchObject({ id: 3, kind: "must", text: "3. Rule 3 name" });
  expect(note.x).toBeCloseTo(12, 0);
  expect(note.y).toBeCloseTo(8, 0);
});

test("passing rules and rules with no place get none", () => {
  expect(inkNotes([rule(1, { passed: true }), rule(2, { location: [] })], SIZE)).toEqual([]);
  expect(inkNotes(undefined, SIZE)).toEqual([]);
});

test("two points: the note stands between them", () => {
  const [note] = inkNotes([rule(1, { location: [[10, 10], [30, 20]] })], SIZE);
  expect([note.x, note.y]).toEqual([20, 15]);
});

test("many points: still one note per rule", () => {
  const location: Point[] = [[5, 5], [30, 20], [50, 30]];
  const notes = inkNotes([rule(11, { location, kind: "suggest" })], SIZE);
  expect(notes).toHaveLength(1);
  expect(notes[0].kind).toBe("suggest");
});

test("notes on the same spot are moved apart, and stay inside the map", () => {
  const notes = inkNotes([rule(1), rule(2), rule(3, { location: [[0, 0]] })], SIZE);
  expect(notes).toHaveLength(3);
  const spots = new Set(notes.map((n) => `${n.x.toFixed(2)},${n.y.toFixed(2)}`));
  expect(spots.size).toBe(3);
  for (const { x, y } of notes) {
    expect(x).toBeGreaterThanOrEqual(0);
    expect(x).toBeLessThanOrEqual(SIZE[0]);
    expect(y).toBeGreaterThanOrEqual(0);
    expect(y).toBeLessThanOrEqual(SIZE[1]);
  }
});
