import { expect, test } from "vitest";
import type { Question, RunEvent } from "@/lib/api";
import { branchIndex, branchText, choiceLabel, stepRun, stepText, type DemoPath, type DemoSketch, type DemoStep } from "@/lib/demo";
import { afterAnswer, backStep, chosenStart, demoChoice, nextStep, shownPlace } from "@/lib/demo-steps";

const question = (id: string, kind: string, round: number, options: string[]): RunEvent => ({
  event: "question",
  data: { interrupt_id: id, kind, round, rounds: 3, question: "?", skip: "skip", options: options.map((o) => ({ id: o, label: o })) } as Question,
});
const started = (stage: string): RunEvent => ({ event: "stage_started", data: { stage } });

// photo, a reader question, read, check, playtest, round 1, its result, round 2, scene.
// Branching in round 2, round 1 has no card and is skipped, as on the whiteboard photo.
function path(choice: string, branchRound = 1): DemoPath {
  const events: RunEvent[] = [
    started("read"),
    question("q-read", "outside", 0, ["outside", "map"]),
    started("read"),
    started("check"),
    started("playtest"),
    started("propose_fixes"),
    question("q1", "fix_round", 1, branchRound === 1 ? ["option_1", "option_2"] : []),
    started("apply"),
    started("propose_fixes"),
    question("q2", "fix_round", 2, ["option_1"]),
    started("scene"),
    { event: "finished", data: { status: "done", cost_usd: 0 } },
  ];
  const step = (kind: DemoStep["kind"], cut: number, answer?: string): DemoStep => ({
    kind, cut, stages: events.slice(0, cut).filter((e) => e.event === "stage_started").length,
    version: cut > 2 ? 1 : null, check: null, playtest: null, ...(answer ? { answer } : {}),
  });
  return {
    sketch: "paper",
    choice,
    run: { id: "paper", stages: [], versions: [{ version: 1, stage: "read", note: "" }] } as unknown as DemoPath["run"],
    events,
    steps: [
      step("photo", 0),
      step("question", 2, "outside"),
      step("read", 3),
      step("check", 4),
      step("playtest", 5),
      step("question", 7, branchRound === 1 ? choice : "skip"),
      step("result", 8),
      step("question", 10, branchRound === 2 ? choice : "option_1"),
      step("scene", 12),
    ],
    layouts: {}, checks: {}, playtests: {}, rounds: {}, frames: {}, barriers: {},
    scene: { layout_version: 1, theme: "desert", themes: [] },
    left_out: [],
    branch_round: branchRound,
  };
}

const sketch: DemoSketch = {
  id: "paper", title: "Paper", note: "", photo: "/p.png", branch_round: 1,
  choices: ["option_1", "option_2", "skip"], paths: ["option_1", "option_2", "skip"],
};
const whiteboard: DemoSketch = {
  id: "whiteboard", title: "Whiteboard", note: "", photo: "/w.png", branch_round: 2,
  choices: ["option_1", "skip"], paths: ["option_1", "skip"],
};

test("the branch is fix round 1's question", () => {
  expect(branchIndex(path("option_1"))).toBe(5);
});

test("before a choice the steps stop at fix round 1, and Next is off there", () => {
  const p = path("option_1");
  expect(shownPlace(p, { choice: null, step: 8 })).toEqual({ choice: null, step: 5 });
  expect(nextStep(p, { choice: null, step: 4 })).toEqual({ choice: null, step: 5 });
  expect(nextStep(p, { choice: null, step: 5 })).toBeNull();
});

test("each round-1 choice, Skip too, opens its own path after the branch", () => {
  const place = { choice: null, step: 5 };
  for (const choice of sketch.paths) {
    expect(afterAnswer(sketch, path(sketch.paths[0]), place, choice)).toEqual({ choose: choice });
    expect(chosenStart(path(choice))).toEqual({ choice, step: 6 });
  }
  expect(afterAnswer(sketch, path("option_1"), place, "option_9")).toBeNull();
  expect(demoChoice(sketch, path("option_1"), place)).toEqual({ prepared: "option_1", choices: sketch.paths, branch: true });
});

test("after round 1 only the saved answer goes on, and Next runs to the scene", () => {
  const p = path("option_2");
  const later = { choice: "option_2", step: 7 };
  expect(demoChoice(sketch, p, later)).toEqual({ prepared: "option_1", choices: ["option_1"], branch: false });
  expect(afterAnswer(sketch, p, later, "option_1")).toEqual({ go: { choice: "option_2", step: 8 } });
  expect(nextStep(p, { choice: "option_2", step: 8 })).toBeNull();
});

test("a reader question goes on with the saved answer whatever is sent", () => {
  const p = path("option_1");
  expect(afterAnswer(sketch, p, { choice: null, step: 1 }, "map")).toEqual({ go: { choice: null, step: 2 } });
});

test("Back to fix round 1 undoes the choice", () => {
  const p = path("skip");
  expect(backStep(p, { choice: "skip", step: 7 })).toEqual({ choice: "skip", step: 6 });
  expect(backStep(p, { choice: "skip", step: 6 })).toEqual({ choice: null, step: 5 });
  expect(backStep(p, { choice: null, step: 0 })).toBeNull();
});

test("a step's run shows only what had happened by then", () => {
  const p = path("option_1");
  expect(stepRun(p, 0)).toMatchObject({ status: "queued", question: null, layout: null, versions: [] });
  expect(stepRun(p, 5)).toMatchObject({ status: "waiting", question: { interrupt_id: "q1" } });
  expect(stepRun(p, 8).status).toBe("done");
});

test("a sketch that branches in round 2 goes through round 1 with Skip, then each choice opens its path", () => {
  const p = path("option_1", 2);
  expect(branchIndex(p)).toBe(7);
  const round1 = { choice: null, step: 5 };
  expect(demoChoice(whiteboard, p, round1)).toEqual({ prepared: "skip", choices: ["skip"], branch: false });
  expect(afterAnswer(whiteboard, p, round1, "skip")).toEqual({ go: { choice: null, step: 6 } });
  expect(nextStep(p, { choice: null, step: 6 })).toEqual({ choice: null, step: 7 });
  expect(shownPlace(p, { choice: null, step: 8 })).toEqual({ choice: null, step: 7 });
  const round2 = { choice: null, step: 7 };
  expect(nextStep(p, round2)).toBeNull();
  expect(demoChoice(whiteboard, p, round2)).toEqual({ prepared: "option_1", choices: ["option_1", "skip"], branch: true });
  for (const choice of whiteboard.paths) {
    expect(afterAnswer(whiteboard, p, round2, choice)).toEqual({ choose: choice });
    expect(chosenStart(path(choice, 2))).toEqual({ choice, step: 8 });
  }
  expect(backStep(path("skip", 2), { choice: "skip", step: 8 })).toEqual({ choice: null, step: 7 });
});

test("the step texts name the branch round", () => {
  const p = path("skip", 2);
  expect(stepText(p, 5)).toEqual({
    title: "Fix round 1 of 3: no safe change",
    text: "Nothing this round may change makes the map better, so Skip goes on. You choose in round 2.",
  });
  expect(stepText(p, 7).title).toBe("Fix round 2 of 3: your choice");
  expect(choiceLabel(p, "skip")).toBe("Skip round 2");
  expect(choiceLabel(p, "option_1")).toBe("Card 1: option_1");
  expect(stepText(path("skip"), 5).title).toBe("Fix round 1 of 3: your choice");
  expect(choiceLabel(path("skip"), "skip")).toBe("Skip round 1");
  expect(branchText(2, 1)).toBe("Fix round 2: 1 card or Skip, each with its own saved result.");
});
