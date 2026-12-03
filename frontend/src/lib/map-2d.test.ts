import { expect, test } from "vitest";
import type { Check, Playtest, RuleResult } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { currentCheck, currentScene, currentPlaytest, KILL_OPACITY, killCells, killOpacity, layoutProblem, newestVersion, plainRuleWords, planRuleMarks, rateText, ruleExplanation, ruleNote, sortRules } from "./map-2d";

const rule = (id: number, over: Partial<RuleResult> = {}): RuleResult => ({
  id,
  name: `Rule name ${id}`,
  kind: "must",
  passed: false,
  value: 1,
  threshold: 0,
  unit: "m",
  explanation: `Explained ${id}.`,
  location: [],
  ...over,
});

const layout: Layout = {
  version: 1,
  size_m: [80, 60],
  walls: [{ a: [0, 0], b: [10, 0] }],
  covers: [],
  markers: { spawn_a: [5, 5], spawn_b: [50, 5], objective: [30, 30] },
};

test("newestVersion is the highest version, or null", () => {
  expect(newestVersion([])).toBeNull();
  const v = (version: number) => ({ version, stage: "x", note: "" });
  expect(newestVersion([v(1), v(3), v(2)])).toBe(3);
});

test("a check counts only for the layout version it was made on", () => {
  const check: Check = { layout_version: 1, passed: false, rules: [] };
  const v = (version: number) => ({ version, stage: "x", note: "" });
  expect(currentCheck(check, [v(1)])).toBe(check);
  expect(currentCheck(check, [v(1), v(2)])).toBeNull(); // a fix made version 2
  expect(currentCheck(check, [])).toBeNull();
  expect(currentCheck(null, [v(1)])).toBeNull();
});

test("a scene counts only for the layout version it was built from", () => {
  const scene = { layout_version: 2, theme: "industrial", themes: [] };
  const v = (version: number) => ({ version, stage: "x", note: "" });
  expect(currentScene(scene, [v(1), v(2)])).toBe(scene);
  expect(currentScene(scene, [v(1), v(2), v(3)])).toBeNull();
  expect(currentScene(scene, [])).toBeNull();
  expect(currentScene(null, [v(2)])).toBeNull();
});

test("layoutProblem refuses a map it cannot scale", () => {
  expect(layoutProblem(layout)).toBeNull();
  expect(layoutProblem({ ...layout, size_m: [0, 60] })).toMatch(/size/);
  expect(layoutProblem({ ...layout, size_m: [Number.NaN, 60] })).toMatch(/size/);
  expect(layoutProblem({ ...layout, walls: undefined } as unknown as Layout)).toMatch(/missing/);
});

test("must rules come before suggestions, then by number", () => {
  const sorted = sortRules([rule(4, { kind: "suggest" }), rule(9), rule(2)]);
  expect(sorted.map((r) => r.id)).toEqual([2, 9, 4]);
});

// How a rule's `location` points become marks (the generic rule; no rule number matters).
test.each([
  ["no points: listed only, no mark", [], 0, 0],
  ["one point: a badge on it", [[10, 10]], 1, 0],
  ["two points: a line and one badge", [[10, 10], [20, 10]], 1, 1],
  ["three points: a badge on each", [[10, 10], [20, 10], [30, 10]], 3, 0],
] as const)("%s", (_name, location, badges, lines) => {
  const marks = planRuleMarks([rule(1, { location: location.map((p) => [...p]) as [number, number][] })], 1.8);
  expect(marks.badges).toHaveLength(badges);
  expect(marks.lines).toHaveLength(lines);
});

test("a two-point rule puts its badge in the middle of the line", () => {
  const { badges, lines } = planRuleMarks([rule(2, { location: [[10, 10], [30, 20]] })], 1.8);
  expect(lines[0]).toMatchObject({ from: [10, 10], to: [30, 20] });
  expect(badges[0].at).toEqual([20, 15]);
});

test("rules that hold are not marked", () => {
  const marks = planRuleMarks([rule(1, { passed: true, location: [[10, 10]] })], 1.8);
  expect(marks.badges).toHaveLength(0);
});

test("badges on the same spot are spread apart, the same way each time", () => {
  const same = [rule(1), rule(2), rule(3)].map((r) => ({ ...r, location: [[10, 10], [30, 10]] as [number, number][] }));
  const first = planRuleMarks(same, 1.8);
  expect(first.badges).toHaveLength(3);
  for (const a of first.badges) {
    for (const b of first.badges) {
      if (a !== b) expect(Math.hypot(a.at[0] - b.at[0], a.at[1] - b.at[1])).toBeGreaterThanOrEqual(1.8 * 2);
    }
  }
  expect(planRuleMarks(same, 1.8)).toEqual(first);
});

test("badges keep clear of the spawns and the objective", () => {
  const spawn: [number, number] = [18, 26];
  const { badges } = planRuleMarks([rule(11, { location: [spawn] })], 1.8, { avoid: [spawn], avoidRadius: 1.3 });
  const [x, y] = badges[0].at;
  expect(Math.hypot(x - spawn[0], y - spawn[1])).toBeGreaterThanOrEqual(1.8 + 1.3);
});

test("badges nudged off a crowded spot stay inside the map", () => {
  const r = 1.8;
  const size: [number, number] = [80, 60];
  const rules = [1, 2, 3, 4].map((id) => rule(id, { location: [[0.5, 0.5]] }));
  const { badges } = planRuleMarks(rules, r, { size });
  expect(badges).toHaveLength(4);
  for (const { at: [x, y] } of badges) {
    expect(x).toBeGreaterThanOrEqual(r);
    expect(y).toBeGreaterThanOrEqual(r);
    expect(x).toBeLessThanOrEqual(size[0] - r);
    expect(y).toBeLessThanOrEqual(size[1] - r);
  }
  expect(new Set(badges.map((b) => b.at.join())).size).toBe(4);
});

test("when every nearby spot is taken, the badge goes where it overlaps least", () => {
  const r = 1.8;
  // A small map where only about nine badges fit and 12 rules want the same spot.
  const rules = Array.from({ length: 12 }, (_, i) => rule(i + 1, { location: [[7, 7]] }));
  const { badges } = planRuleMarks(rules, r, { size: [14, 14] });
  expect(badges).toHaveLength(12);
  const last = badges[11].at;
  const nearest = Math.min(...badges.slice(0, 11).map((b) => Math.hypot(b.at[0] - last[0], b.at[1] - last[1])));
  expect(nearest).toBeGreaterThan(0); // not simply stacked on another badge's spot
});

test("the playtest counts only when it was played on the newest layout", () => {
  const versions = [1, 2].map((version) => ({ version, stage: "x", note: "" }));
  const played = (layout_version: number) => ({ layout_version }) as Playtest;
  expect(currentPlaytest(played(2), versions)).not.toBeNull();
  expect(currentPlaytest(played(1), versions)).toBeNull();
  expect(currentPlaytest(null, versions)).toBeNull();
  expect(currentPlaytest(played(1), [])).toBeNull();
});

test("kill cells: only cells with kills, shaded against the busiest, clipped to the map", () => {
  const zones = { cell_m: 5, cols: 3, rows: 2, counts: [[0, 4, 0], [2, 0, 1]] };
  const cells = killCells(zones, [12, 8]);
  expect(cells).toEqual([
    { x: 5, y: 0, w: 5, h: 5, count: 4, share: 1 },
    { x: 0, y: 5, w: 5, h: 3, count: 2, share: 0.5 },
    { x: 10, y: 5, w: 2, h: 3, count: 1, share: 0.25 },
  ]);
  expect(killCells({ ...zones, counts: [[0, 0, 0], [0, 0, 0]] }, [12, 8])).toEqual([]);
  expect(killCells({ ...zones, cell_m: 0 }, [12, 8])).toEqual([]);
});

test("win rates read as a percentage with the interval, one decimal", () => {
  expect(rateText(0.516, [0.476, 0.556])).toBe("51.6% (47.6-55.6%)");
  expect(rateText(0.5, null)).toBe("50.0%");
  expect(rateText(null, null)).toBe("no decided rounds");
});

test("a rate just outside the fair band never reads as inside it", () => {
  expect(rateText(0.552, null)).toBe("55.2%");
  expect(rateText(0.448, null)).toBe("44.8%");
  expect(rateText(0.55, null)).toBe("55.0%"); // on the edge is fair
  expect(rateText(1795 / 3989, null)).toBe("44.999%"); // just under the band never reads as 45.0 or 45.00
  expect(rateText(0.5504, null)).toBe("55.04%"); // would be "55.0%" with one decimal
});

test("rule 3 at 0 s says the enemy sees the spawn right from its own; other times and rules keep their words", () => {
  const camp = (value: number, explanation: string) => rule(3, { value, unit: "s", explanation });
  expect(
    ruleExplanation(camp(0, "An enemy from spawn B reaches a spot that sees spawn A in only 0.0 s (needs 5.0 s). Block that view with a wall or tall cover.")),
  ).toBe("An enemy sees spawn A right from spawn B (needs 5.0 s). Block that view with a wall or tall cover.");
  const later = "An enemy from spawn A reaches a spot that sees spawn B in only 3.8 s (needs 5.0 s).";
  expect(ruleExplanation(camp(3.8, later))).toBe(later);
  expect(ruleExplanation(rule(8, { explanation: "in only 0.0 s" }))).toBe("in only 0.0 s");
  // Also where the sentence is quoted inside a longer text, such as a fix round's escalation.
  expect(plainRuleWords("rule 3 still fails (An enemy from spawn A reaches a spot that sees spawn B in only 0.0 s (needs 5.0 s))")).toBe(
    "rule 3 still fails (An enemy sees spawn B right from spawn A (needs 5.0 s))",
  );
});

test("a picked rule's note: its value with a metre, second or percent unit, else its number", () => {
  expect(ruleNote(rule(8, { value: 52.34, unit: "m" }))).toBe("rule 8: 52.3 m");
  expect(ruleNote(rule(3, { value: 0, unit: "s" }))).toBe("rule 3: 0 s");
  expect(ruleNote(rule(11, { value: 25.4, unit: "%" }))).toBe("rule 11: 25.4%");
  expect(ruleNote(rule(2, { value: 1, unit: "can see" }))).toBe("rule 2");
  expect(ruleNote(rule(6, { value: null, unit: "m" }))).toBe("rule 6");
});

test("kill-zone opacity runs from the quietest to the busiest cell", () => {
  expect(killOpacity(0)).toBe(KILL_OPACITY.min);
  expect(killOpacity(1)).toBe(KILL_OPACITY.max);
  expect(killOpacity(0.25)).toBeGreaterThan(killOpacity(0.1));
});
