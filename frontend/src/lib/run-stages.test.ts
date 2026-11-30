import { expect, test } from "vitest";
import type { RunEvent } from "@/lib/api";
import { deriveTimeline, type StageStatus } from "@/lib/run-stages";

const started = (stage: string): RunEvent => ({ event: "stage_started", data: { stage } });
const finishedStage = (stage: string): RunEvent => ({ event: "stage_finished", data: { stage } });
const progress = (stage: string, value: number): RunEvent => ({
  event: "progress",
  data: { stage, progress: value },
});
const question = (): RunEvent => ({
  event: "question",
  data: { interrupt_id: "q1", round: 1, question: "Which?", options: [], skip: "skip" },
});

// Status of Read, Check, Playtest, Fix rounds, Scene.
function statuses(events: RunEvent[]): StageStatus[] {
  return deriveTimeline(events).stages.map((stage) => stage.status);
}

test("a new run has every stage not started", () => {
  expect(statuses([])).toEqual(Array(5).fill("not_started"));
});

test("a running stage shows its progress, a finished one is done", () => {
  const events = [started("read"), finishedStage("read"), started("check"), progress("check", 0.4)];
  const timeline = deriveTimeline(events);
  expect(timeline.stages.map((s) => s.status)).toEqual([
    "done",
    "running",
    "not_started",
    "not_started",
    "not_started",
  ]);
  expect(timeline.stages[1].progress).toBe(0.4);
  expect(timeline.stages[0].progress).toBeNull();
});

test("progress is kept between 0 and 1", () => {
  const timeline = deriveTimeline([started("read"), progress("read", 1.7)]);
  expect(timeline.stages[0].progress).toBe(1);
});

test("a question marks the running stage as waiting only while it is the newest event", () => {
  const asked = [started("read"), question()];
  expect(statuses(asked)[0]).toBe("waiting");
  // After the answer the stage starts again and runs on.
  expect(statuses([...asked, started("read")])[0]).toBe("running");
  expect(statuses([...asked, started("read"), finishedStage("read")])[0]).toBe("done");
});

test("the fix rounds stage groups propose, approve and apply", () => {
  const events = [started("propose_fixes"), finishedStage("propose_fixes"), started("approve")];
  expect(statuses([...events, question()])[3]).toBe("waiting");
  expect(statuses(events)[3]).toBe("running");
  const applied = [...events, finishedStage("approve"), started("apply"), finishedStage("apply")];
  expect(statuses(applied)[3]).toBe("running"); // the rounds go on until the scene starts
  expect(statuses([...applied, started("scene")])[3]).toBe("done");
});

test("a stage that runs again in round 2 goes back to running and the later ones to not started", () => {
  const round1 = [
    started("check"),
    finishedStage("check"),
    started("playtest"),
    finishedStage("playtest"),
  ];
  expect(statuses(round1).slice(1, 3)).toEqual(["done", "done"]);
  expect(statuses([...round1, started("check")]).slice(1, 3)).toEqual(["running", "not_started"]);
});

test("a question under the read_question stage name belongs to Read", () => {
  const asked = [started("read_question"), question()];
  expect(statuses(asked)[0]).toBe("waiting");
  expect(statuses([...asked, started("read"), finishedStage("read")])[0]).toBe("done");
});

test("a stage name the timeline does not know changes nothing else", () => {
  expect(statuses([started("read"), finishedStage("read"), started("mystery")])).toEqual([
    "done",
    ...Array(4).fill("not_started"),
  ]);
});

test("a question with no stage running is still pending, so there is a way to answer it", () => {
  const timeline = deriveTimeline([question()]);
  expect(timeline.questionPending).toBe(true);
  expect(timeline.stages.every((s) => s.status === "not_started")).toBe(true);
  const unknown = deriveTimeline([started("mystery"), question()]);
  expect(unknown.questionPending).toBe(true);
  expect(deriveTimeline([question(), started("read")]).questionPending).toBe(false);
});

test("an error fails the stage it names and keeps its message", () => {
  const timeline = deriveTimeline([
    started("read"),
    { event: "error", data: { stage: "read", message: "The photo could not be read." } },
  ]);
  expect(timeline.stages[0].status).toBe("failed");
  expect(timeline.error).toEqual({ stage: "read", message: "The photo could not be read." });
});

test("an error without a stage fails the stage that was running", () => {
  const timeline = deriveTimeline([
    started("read"),
    finishedStage("read"),
    started("check"),
    { event: "error", data: { stage: null, message: "Something broke." } },
  ]);
  expect(timeline.stages.map((s) => s.status).slice(0, 3)).toEqual(["done", "failed", "not_started"]);
});

test("an error with no stage and nothing running fails no stage", () => {
  const timeline = deriveTimeline([{ event: "error", data: { stage: null, message: "Nope." } }]);
  expect(timeline.stages.every((s) => s.status === "not_started")).toBe(true);
  expect(timeline.error?.message).toBe("Nope.");
});

test("finished with done is a success", () => {
  const events: RunEvent[] = [
    started("scene"),
    finishedStage("scene"),
    { event: "finished", data: { status: "done", cost_usd: 0 } },
  ];
  const timeline = deriveTimeline(events);
  expect(timeline.finished).toBe(true);
  expect(timeline.stoppedAs).toBeNull();
});

test("finished with another status is stopped, not a success", () => {
  const timeline = deriveTimeline([
    started("playtest"),
    { event: "finished", data: { status: "stalled", cost_usd: 0 } },
  ]);
  expect(timeline.finished).toBe(false);
  expect(timeline.stoppedAs).toBe("stalled");
  expect(timeline.stages[2].status).toBe("stopped");
});

const round: RunEvent[] = [
  started("propose_fixes"),
  finishedStage("propose_fixes"),
  started("approve"),
  finishedStage("approve"),
  started("apply"),
  finishedStage("apply"),
  started("check"),
  finishedStage("check"),
  started("playtest"),
  finishedStage("playtest"),
];

const fixOf = (events: RunEvent[]) => deriveTimeline(events).stages[3];

test("the fix stage keeps its rounds when check and playtest run again, and says it is running", () => {
  const events = [started("playtest"), finishedStage("playtest"), ...round];
  expect(fixOf(events)).toMatchObject({ status: "running", note: "1 round done so far" });
  expect(fixOf([...events, started("propose_fixes")]).status).toBe("running");
  expect(fixOf([...events, started("propose_fixes"), started("approve"), question()]).status).toBe("waiting");
});

test("the fix stage is done once the scene starts after rounds", () => {
  const events = [...round, ...round, started("scene")];
  expect(fixOf(events)).toMatchObject({ status: "done", note: "2 rounds done" });
  const done: RunEvent = { event: "finished", data: { status: "done", cost_usd: 0 } };
  expect(statuses([...events, finishedStage("scene"), done])).toEqual([
    "not_started",
    "done",
    "done",
    "done",
    "done",
  ]);
});

test("a stop answer goes to the scene without an apply: the stage is done", () => {
  const events = [
    started("propose_fixes"),
    finishedStage("propose_fixes"),
    started("approve"),
    finishedStage("approve"),
    started("scene"),
  ];
  expect(fixOf(events)).toMatchObject({ status: "done", note: "No fix applied" });
});

test("the fix stage is skipped when the scene follows the playtest with no round", () => {
  const events = [started("playtest"), finishedStage("playtest"), started("scene")];
  expect(fixOf(events)).toMatchObject({ status: "skipped", note: "Not needed, the map met the goal" });
  expect(fixOf([started("playtest")]).status).toBe("not_started");
});

test("the Openings step after the rounds belongs to the fix stage", () => {
  const rounds = [started("propose_fixes"), finishedStage("propose_fixes"), started("approve"), finishedStage("approve")];
  const openings = [...rounds, started("openings"), finishedStage("openings"), started("approve_fence")];
  expect(fixOf([...openings, question()]).status).toBe("waiting");
  const fenced = [...openings, finishedStage("approve_fence"), started("apply_fence"), finishedStage("apply_fence")];
  expect(fixOf([...fenced, started("check")]).status).toBe("running"); // the bots look at the fence
});

test("a met goal with no fence still reads as no fix needed; a fence alone is a fix", () => {
  const met = [started("playtest"), finishedStage("playtest"), started("openings"), finishedStage("openings")];
  expect(fixOf([...met, started("scene")])).toMatchObject({ status: "skipped", note: "Not needed, the map met the goal" });
  // as the graph runs it: the fence, the rules and bots again, the step looks again, the scene
  const again = [started("check"), finishedStage("check"), started("playtest"), finishedStage("playtest")];
  const fence = [
    ...[...met, started("approve_fence"), finishedStage("approve_fence"), started("apply_fence"), finishedStage("apply_fence")],
    ...[...again, started("openings"), finishedStage("openings"), started("scene")],
  ];
  expect(fixOf(fence)).toMatchObject({ status: "done", note: "A low fence added" });
});

test("a run stopped between rounds does not show the fix stage as running", () => {
  const stalled: RunEvent = { event: "finished", data: { status: "stalled", cost_usd: 0 } };
  expect(fixOf([...round, stalled])).toMatchObject({ status: "stopped", note: "1 round done" });
});

test("an error between rounds fails the fix stage, as it does the stage that was running", () => {
  const broke: RunEvent = { event: "error", data: { stage: null, message: "Something broke." } };
  const timeline = deriveTimeline([...round.slice(0, 8), started("playtest"), broke]);
  expect(timeline.stages[2].status).toBe("failed");
  expect(timeline.stages[3]).toMatchObject({ status: "failed", note: "1 round done" });
});
