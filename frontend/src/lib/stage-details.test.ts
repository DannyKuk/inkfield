import { expect, test } from "vitest";
import type { Check, FixOption, KillZones, Playtest, RunEvent, RunVersion, Scene } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import type { RoundEntry } from "@/lib/round-history";
import { canOpen, checkFound, fixRoundLines, howItWorks, killWords, playtestFound, readFound, sceneFound } from "./stage-details";

const markers: Layout["markers"] = { spawn_a: [5, 5], spawn_b: [75, 5], objective: [40, 55] };
const grid = (cells: [number, number, number][]): KillZones => {
  const counts = Array.from({ length: 30 }, () => Array<number>(40).fill(0));
  for (const [row, col, n] of cells) counts[row][col] = n;
  return { cell_m: 2, cols: 40, rows: 30, counts };
};

// Kill zones in words: the mark kills are nearest to, the share near X, the deadliest cell.
test.each<[string, KillZones, number | null, Partial<Record<"where" | "nearX" | "hotspot", string | null>>]>([
  ["no kills", grid([]), null, { where: null, nearX: null, hotspot: null }],
  ["no kills, near X measured", grid([]), 0, { where: null, nearX: "0% of kills happen within 8 m of X.", hotspot: null }],
  [
    "all at one mark",
    grid([[27, 20, 9]]),
    0.8,
    {
      where: "Most kills (100%) happen closest to X.",
      nearX: "80% of kills happen within 8 m of X.",
      hotspot: "The deadliest spot is around (41, 55) m: 9 kills in one 2 m square.",
    },
  ],
  ["a clear leader", grid([[2, 2, 3], [27, 20, 9]]), null, { where: "Most kills (75%) happen closest to X.", nearX: null }],
  // 40 / 35 / 25: a plurality is not "most".
  [
    "a plurality, no majority",
    grid([[2, 2, 35], [2, 37, 25], [27, 20, 40]]),
    null,
    { where: "Kills are spread out: the biggest share (40%) is closest to X." },
  ],
  [
    "exactly half is not most",
    grid([[2, 2, 5], [27, 20, 5]]),
    null,
    { where: "Kills are split between spawn A and X (50% each)." },
  ],
  [
    "three-way tie",
    grid([[2, 2, 4], [2, 37, 4], [27, 20, 4]]),
    null,
    { where: "Kills are split between spawn A, spawn B and X (33% each)." },
  ],
  [
    "two marks tie",
    grid([[2, 2, 5], [2, 37, 5]]),
    null,
    {
      where: "Kills are split between spawn A and spawn B (50% each).",
      hotspot: "2 squares tie for the most kills (5 each).",
    },
  ],
])("kill words: %s", (_name, zones, nearX, expected) => {
  expect(killWords(zones, markers, nearX, 8)).toMatchObject(expected);
});

const layout: Layout = {
  version: 1,
  size_m: [80, 60],
  walls: [{ a: [0, 0], b: [10, 0] }, { a: [10, 0], b: [10, 8] }],
  covers: [
    { points: [[1, 1], [2, 1], [2, 2]], height: "low" },
    { points: [[5, 5], [6, 5], [6, 6]], height: "full" },
    { points: [[7, 7], [8, 7], [8, 8]], height: "low", fence: true },
  ],
  markers,
};
const asked = (id: string, question: string, kind?: string): RunEvent => ({
  event: "question",
  data: { interrupt_id: id, round: 1, question, options: [], skip: "skip", kind },
});
const v = (version: number, stage = "apply"): RunVersion => ({ version, stage, note: "" });

test("read: counts, marks and the questions asked while reading", () => {
  const events = [asked("a", "Which mark is A?", "letters"), asked("a", "Which mark is A?", "letters"), asked("f", "Fix?", "fix_round")];
  expect(readFound(layout, [v(1, "read")], events)).toEqual({
    walls: 2,
    fullCovers: 1,
    lowCovers: 1, // the fence is not a cover Read found
    marks: ["A", "B", "X"], // as many as the layout holds
    changed: false,
    version: 1,
    questions: ["Which mark is A?"],
  });
});

test("read: lists only the marks the layout has", () => {
  const partial = { ...layout, markers: { spawn_a: [5, 5], objective: [40, 55] } } as unknown as Layout;
  expect(readFound(partial, [v(1, "read")], []).marks).toEqual(["A", "X"]);
});

test("read: no question asked, and a map changed since", () => {
  const found = readFound(layout, [v(1, "read"), v(2)], []);
  expect(found.questions).toEqual([]);
  expect(found).toMatchObject({ changed: true, version: 2 });
});

const rule = (id: number, over: Partial<Check["rules"][number]> = {}): Check["rules"][number] => ({
  id,
  name: `Rule ${id}`,
  kind: "must",
  passed: true,
  value: 1,
  threshold: 0,
  unit: "",
  explanation: "",
  location: [],
  ...over,
});

test.each<[string, Check["rules"], string]>([
  ["all pass", [rule(1), rule(2)], "All 2 rules pass."],
  ["one must fails", [rule(1), rule(2, { passed: false })], "1 must rule fails; 1 pass."],
  ["musts and a suggestion", [rule(1, { passed: false }), rule(2, { passed: false }), rule(3, { passed: false, kind: "suggest" }), rule(4)], "2 must rules fail, 1 suggestion not met; 1 pass."],
  ["only a suggestion", [rule(1), rule(2, { passed: false, kind: "suggest" })], "1 suggestion not met; 1 pass."],
])("check headline: %s", (_name, rules, headline) => {
  expect(checkFound({ layout_version: 1, passed: true, rules }, [v(1)]).headline).toBe(headline);
});

test("check: results for an older map are flagged", () => {
  const check: Check = { layout_version: 1, passed: true, rules: [rule(1)] };
  expect(checkFound(check, [v(1), v(2)])).toMatchObject({ current: false, version: 1 });
  expect(checkFound(check, [v(1)])).toMatchObject({ current: true });
});

const side = { a_win_rate: 0.5, a_win_ci95: [0.47, 0.53] };
const playtest = (over: Partial<Playtest>): Playtest =>
  ({
    layout_version: 1,
    rounds: 600,
    normal: side,
    swapped: side,
    spawn_a_win_rate: 0.5,
    kills_near_x: 0.3,
    first_contact_s: 5,
    round_s: 30.04,
    fair: true,
    ...over,
  }) as Playtest;

// The same call the Bots sheet makes.
test.each<[string, Partial<Playtest>, string]>([
  ["fair", { fair: true }, "The map looks fair to the bots."],
  ["leans to A", { fair: false, spawn_a_win_rate: 0.69 }, "Spawn A's side wins too often."],
  ["leans to B", { fair: false, spawn_a_win_rate: 0.3 }, "Spawn B's side wins too often."],
  ["pooled fair, one side not", { fair: false, spawn_a_win_rate: 0.5 }, "Not fair from both sides."],
])("playtest verdict: %s", (_name, over, verdict) => {
  expect(playtestFound(playtest(over), [v(1)]).verdict).toBe(verdict);
});

test("playtest: rounds are per arrangement, times in seconds", () => {
  expect(playtestFound(playtest({ first_contact_s: null }), [v(1)])).toMatchObject({
    roundsEach: 600,
    roundsAll: 1200,
    firstContact: null,
    roundLength: "30.0 s",
  });
});

const entry = (over: Partial<RoundEntry>): RoundEntry => ({
  round: 1,
  kind: "spawns",
  outcome: "approved",
  label: "Move spawn B 4 m up",
  option: "a",
  cost: 2,
  version: 2,
  ...over,
});
const option = { id: "a", reason: "An enemy from spawn B reaches a spot that sees spawn A in only 0.0 s", fixes: [3, 12] } as FixOption;
const fixQ = (round: number, options: FixOption[], escalation = "Rule 3 still fails.", failing = [3, 12]): RunEvent => ({
  event: "question",
  data: { interrupt_id: `q${round}`, round, question: "?", kind: "fix_round", round_kind: "spawns", options, escalation, failing, skip: "skip" } as never,
});
const edited: RunEvent = { event: "edited", data: { version: 3 } };

test("fix rounds: the choice, why (from the option) and what it fixed", () => {
  expect(fixRoundLines([entry({})], [fixQ(1, [option])])).toEqual([
    {
      key: "1.0",
      round: "Round 1",
      kind: "Spawns",
      choice: "Move spawn B 4 m up",
      why: "An enemy sees spawn A right from spawn B", // plain words, never "0.0 s"
      about: null,
      detail: null,
      cost: "2",
      fixes: [3, 12],
    },
  ]);
});

test("fix rounds: a skip says what the round was about; a stop and kept openings are named", () => {
  const lines = fixRoundLines(
    [
      entry({ outcome: "skipped", label: null, option: null, cost: null, version: null }),
      entry({ round: 2, outcome: "stopped", label: null, option: null, cost: null, version: null, kind: "objective" }),
      entry({ round: 3, kind: null, outcome: "skipped", label: null, option: null, cost: null, version: null, openings: true }),
    ],
    [fixQ(1, [option], "Round 1 may change the spawns.")],
  );
  // One short line; the escalation text is for the fold.
  expect(lines.map((l) => [l.round, l.kind, l.choice, l.about])).toEqual([
    ["Round 1", "Spawns", "Skipped, nothing changed", "Rules 3 and 12 still fail."],
    ["Round 2", "Objective", "Stopped fixing here", null],
    ["Openings", null, "Kept the openings open", null],
  ]);
  expect(lines[0].detail).toBe("Round 1 may change the spawns.");
});

test("fix rounds: a retried round uses its newest question", () => {
  const first = { ...option, reason: "old" } as FixOption;
  const second = { ...option, reason: "new" } as FixOption;
  expect(fixRoundLines([entry({})], [fixQ(1, [first]), fixQ(1, [second])])[0].why).toBe("new");
});

test("fix rounds: rounds start over after an edit; each pass keeps its own question and a unique key", () => {
  const one = { ...option, reason: "first pass" } as FixOption;
  const two = { ...option, reason: "second pass", fixes: [5] } as FixOption;
  const lines = fixRoundLines([entry({}), entry({ cost: 3 })], [fixQ(1, [one]), edited, fixQ(1, [two])]);
  expect(lines.map((l) => [l.key, l.why, l.fixes])).toEqual([
    ["1.0", "first pass", [3, 12]],
    ["1.1", "second pass", [5]],
  ]);
});

test("fix rounds: a retry in a pass is not taken for the next pass", () => {
  const one = { ...option, reason: "retried" } as FixOption;
  const two = { ...option, reason: "later pass" } as FixOption;
  const lines = fixRoundLines([entry({}), entry({})], [fixQ(1, [{ ...option, reason: "tried" } as FixOption]), fixQ(1, [one]), edited, fixQ(1, [two])]);
  expect(lines.map((l) => l.why)).toEqual(["retried", "later pass"]);
});

const scene = (over: Partial<Scene> = {}): Scene => ({
  layout_version: 2,
  theme: "desert",
  themes: [
    { name: "desert", glb: "", preview: "", sky: "#fff" },
    { name: "industrial", glb: "", preview: "", sky: "#fff" },
  ],
  ...over,
});

test("scene: version, themes with the first one named, and the note", () => {
  expect(sceneFound(scene({ note: "Rule 3 still fails in only 0.0 s" }), [v(1), v(2)])).toMatchObject({
    version: 2,
    current: true,
    themes: ["Desert", "Industrial"],
    first: "Desert",
  });
  expect(sceneFound(scene(), [v(1), v(2), v(3)]).current).toBe(false);
});

test("two lines on how each stage works; the rule count comes from the run", () => {
  expect(howItWorks("check", 11)).toContain("11 map rules");
  expect(howItWorks("check")).toContain("the map rules");
  for (const key of ["read", "check", "playtest", "fix", "scene"] as const) expect(howItWorks(key).length).toBeLessThan(260);
});

test("only finished or skipped stages open", () => {
  expect(["done", "skipped"].every(canOpen)).toBe(true);
  expect(["running", "waiting", "failed", "stopped", "not_started"].some(canOpen)).toBe(false);
});
