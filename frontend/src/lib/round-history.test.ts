import { expect, test } from "vitest";
import type { FixRoundKind, RunEvent, RunStage, RunVersion } from "@/lib/api";
import { roundHistory } from "./round-history";

const row = (stage: string, round: number | null, layout_version: number, outcome: RunStage["outcome"] = "done"): RunStage => ({
  stage,
  round,
  layout_version,
  started: "2026-01-01T00:00:00.000Z",
  seconds: 1,
  cost_usd: 0,
  outcome,
});

const ask = (round: number, round_kind: FixRoundKind, options: [string, string, number][]): RunEvent => ({
  event: "question",
  data: {
    interrupt_id: `q${round}`,
    round,
    question: "?",
    kind: "fix_round",
    round_kind,
    options: options.map(([id, label, cost]) => ({ id, label, cost })),
    skip: "skip",
    stop: "stop",
  } as never,
});

const versions: RunVersion[] = [
  { version: 1, stage: "read", note: "as read" },
  { version: 2, stage: "apply", note: "Move spawn B 4 m up", round: 1, option: "a", cost: 2 },
];
const events = [
  ask(1, "spawns", [["a", "Move spawn B 4 m up", 2], ["b", "Move spawn A 5 m left", 2.25]]),
  ask(2, "objective", [["c", "Move X 3 m left", 3]]),
];

// One round as the stage log records it: the question, the answer, then what ran.
const approved = [row("approve", 1, 1, "asked"), row("approve", 1, 1), row("apply", 1, 2)];

test("an approval: the option, its cost and the version it made", () => {
  expect(roundHistory(events, approved, versions)).toEqual([
    { round: 1, kind: "spawns", outcome: "approved", label: "Move spawn B 4 m up", option: "a", cost: 2, version: 2 },
  ]);
});

test("a skip changes no layout version", () => {
  const stages = [...approved, row("approve", 2, 2, "asked"), row("approve", 2, 2), row("apply", 2, 2)];
  expect(roundHistory(events, stages, versions)[1]).toEqual({
    round: 2,
    kind: "objective",
    outcome: "skipped",
    label: null,
    option: null,
    cost: null,
    version: null,
  });
});

test("a stop goes straight to the scene", () => {
  const stages = [...approved, row("approve", 2, 2), row("scene", 3, 2)];
  expect(roundHistory(events, stages, versions).map((e) => [e.round, e.outcome])).toEqual([
    [1, "approved"],
    [2, "stopped"],
  ]);
});

test("a retry is not an entry; the round counts once, with the newest question's kind", () => {
  const again = ask(1, "objective", [["a", "Move spawn B 4 m up", 2.5]]);
  const stages = [row("approve", 1, 1), row("propose_fixes", 1, 1), row("approve", 1, 1), row("apply", 1, 2)];
  expect(roundHistory([events[0], again], stages, versions)).toEqual([
    { round: 1, kind: "objective", outcome: "approved", label: "Move spawn B 4 m up", option: "a", cost: 2, version: 2 },
  ]);
});

test("nothing yet while an answer is still being applied or a question is open", () => {
  expect(roundHistory(events, [row("approve", 1, 1, "asked")], versions)).toEqual([]);
  expect(roundHistory(events, [row("approve", 1, 1)], versions)).toEqual([]);
});

test("a round with no question has no kind; the cost still comes from the version", () => {
  expect(roundHistory([], approved, versions)).toEqual([
    { round: 1, kind: null, outcome: "approved", label: "Move spawn B 4 m up", option: "a", cost: 2, version: 2 },
  ]);
});

test("a version without the cost (an older run) is shown as unknown", () => {
  const old: RunVersion[] = [versions[0], { version: 2, stage: "apply", note: "Move spawn B 4 m up" }];
  expect(roundHistory(events, approved, old)[0]).toMatchObject({ label: "Move spawn B 4 m up", option: null, cost: null });
});

test("a cancelled or failed stage that runs again is not the answer's effect", () => {
  for (const outcome of ["cancelled", "failed"] as const) {
    const stages = [row("approve", 1, 1), row("apply", 1, 1, outcome), row("apply", 1, 2)];
    expect(roundHistory(events, stages, versions)[0]).toMatchObject({ outcome: "approved", version: 2 });
  }
  const skipped = [row("approve", 2, 2), row("apply", 2, 2, "cancelled"), row("apply", 2, 2)];
  expect(roundHistory(events, skipped, versions)[0].outcome).toBe("skipped");
  expect(roundHistory(events, [row("approve", 1, 1), row("apply", 1, 1, "cancelled")], versions)).toEqual([]);
});

test("two options with the same label: the version says which one was approved", () => {
  const twins = ask(1, "spawns", [["a", "Move spawn B 4 m up", 2], ["b", "Move spawn B 4 m up", 3]]);
  const second: RunVersion[] = [versions[0], { ...versions[1], option: "b", cost: 3 }];
  expect(roundHistory([twins], approved, second)[0]).toMatchObject({ option: "b", cost: 3 });
});

test("the Openings step: an approved fence names the version it made; keeping them open is no change", () => {
  const fenced: RunVersion = { version: 3, stage: "apply_fence", note: "Add a low fence across the 2.9 m opening", option: "fence_1", cost: 3 };
  const stages = [...approved, row("openings", 2, 2), row("approve_fence", 2, 2, "asked"), row("approve_fence", 2, 2), row("apply_fence", 2, 3)];
  const kept = [...stages, row("check", 2, 3), row("openings", 2, 3), row("approve_fence", 2, 3), row("scene", 2, 3)];
  expect(roundHistory(events, kept, [...versions, fenced]).slice(1)).toEqual([
    { round: 2, kind: null, openings: true, outcome: "approved", label: fenced.note, option: "fence_1", cost: 3, version: 3 },
    { round: 2, kind: null, openings: true, outcome: "skipped", label: null, option: null, cost: null, version: null },
  ]);
});

test("an edit after the Openings step: the new pass's rounds and Openings follow in order", () => {
  const fence: RunVersion = { version: 3, stage: "apply_fence", note: "Add a low fence across the 2.9 m opening", option: "fence_1", cost: 3 };
  const edit: RunVersion = { version: 4, stage: "edit", note: "Edited" };
  const firstPass = [...approved, row("approve_fence", 2, 2), row("apply_fence", 2, 3), row("scene", 2, 3)];
  const secondPass = [row("approve", 1, 4), row("apply", 1, 4), row("approve_fence", 2, 4), row("scene", 2, 4)];
  const entries = roundHistory(events, [...firstPass, ...secondPass], [...versions, fence, edit]);
  expect(entries.map((e) => [e.openings ? "openings" : e.round, e.outcome])).toEqual([
    [1, "approved"],
    ["openings", "approved"],
    [1, "skipped"],
    ["openings", "skipped"],
  ]);
});
