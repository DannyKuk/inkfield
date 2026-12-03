import { expect, test } from "vitest";
import type { FixProgress, RunEvent } from "@/lib/api";
import { deriveFixRound } from "./fix-progress";

const started = (stage: string): RunEvent => ({ event: "stage_started", data: { stage } });
const finished = (stage: string): RunEvent => ({ event: "stage_finished", data: { stage } });
const progress = (extra: Partial<FixProgress>): RunEvent => ({
  event: "progress",
  data: {
    stage: "propose_fixes",
    progress: 0,
    round: 2,
    rounds: 4,
    round_kind: "objective",
    phase: "ideas",
    option: null,
    options: null,
    bot_rounds_done: null,
    bot_rounds_total: null,
    ...extra,
  },
});
const question: RunEvent = {
  event: "question",
  data: { interrupt_id: "q", round: 2, question: "Which fix?", options: [], skip: "skip" },
};

test("no round before propose_fixes starts", () => {
  expect(deriveFixRound([started("read"), started("check"), started("playtest")])).toBeNull();
});

test("started but no progress yet: a round with nothing known", () => {
  expect(deriveFixRound([started("propose_fixes")])).toMatchObject({ round: null, phase: "ideas", progress: 0 });
});

test("the latest progress event decides, and the ideas count comes from testing", () => {
  const events = [
    started("propose_fixes"),
    progress({}),
    progress({ phase: "testing", progress: 0.3, option: 2, options: 3, bot_rounds_done: 400, bot_rounds_total: 600 }),
    progress({ phase: "retest", progress: 0.8, option: 1, options: 2, bot_rounds_done: 100, bot_rounds_total: 600 }),
  ];
  expect(deriveFixRound(events.slice(0, 2))).toMatchObject({ round: 2, rounds: 4, kind: "objective", phase: "ideas" });
  expect(deriveFixRound(events.slice(0, 3))).toMatchObject({
    phase: "testing",
    option: 2,
    options: 3,
    botDone: 400,
    botTotal: 600,
    ideas: 3,
  });
  expect(deriveFixRound(events)).toMatchObject({ phase: "retest", option: 1, options: 2, ideas: 3, progress: 0.8 });
});

test("it stays while the stage finishes and approve starts, and ends with the question", () => {
  const events = [started("propose_fixes"), progress({ phase: "retest", progress: 1 }), finished("propose_fixes"), started("approve")];
  expect(deriveFixRound(events)).toMatchObject({ phase: "retest", progress: 1 });
  expect(deriveFixRound([...events, question])).toBeNull();
});

test("a retry starts a fresh round, and the next stages end it", () => {
  const events = [started("propose_fixes"), progress({ phase: "testing", option: 1, options: 2 }), finished("propose_fixes"), started("approve"), question];
  expect(deriveFixRound([...events, started("approve"), started("propose_fixes")])).toMatchObject({ round: null, ideas: null });
  expect(deriveFixRound([...events, started("apply")])).toBeNull();
});

test("an error or the end of the run ends it", () => {
  const events = [started("propose_fixes"), progress({})];
  expect(deriveFixRound([...events, { event: "error", data: { message: "x", stage: "propose_fixes" } }])).toBeNull();
  expect(deriveFixRound([...events, { event: "finished", data: { status: "stalled" } } as RunEvent])).toBeNull();
});

test("each new line is kept, newest last, only the newest few, and an event with no line keeps them", () => {
  const lined = (line: string | null | undefined) => progress({ line });
  const names = ["one", "two", "three", "four", "five"];
  const events = [started("propose_fixes"), ...names.map((n) => lined(n)), lined(null), progress({})];
  expect(deriveFixRound(events.slice(0, 3))).toMatchObject({ lines: ["one", "two"], lineCount: 2 });
  expect(deriveFixRound(events)).toMatchObject({ lines: ["two", "three", "four", "five"], lineCount: 5 });
});

test("a repeated line counts again, so the newest line is told apart", () => {
  const events = [started("propose_fixes"), progress({ line: "Checking: move X 3 m left" }), progress({ line: "Checking: move X 3 m left" })];
  expect(deriveFixRound(events)).toMatchObject({ lineCount: 2 });
});

test("a retry starts with no lines", () => {
  const events = [started("propose_fixes"), progress({ line: "old" }), finished("propose_fixes"), started("approve"), question];
  expect(deriveFixRound([...events, started("approve"), started("propose_fixes")])).toMatchObject({ lines: [], lineCount: 0 });
});
