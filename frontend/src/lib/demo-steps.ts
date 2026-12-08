import { branchIndex, stepQuestion, type DemoPath, type DemoSketch } from "@/lib/demo";
import type { DemoChoice } from "@/lib/demo-choice";

/** Where the visitor is: the round-1 choice (null before it) and the step on that choice's path. */
export interface DemoPlace {
  choice: string | null;
  step: number;
}

/** The last step that can be shown: fix round 1 until a choice is made, then the path's scene. */
export function lastStep(path: DemoPath, place: DemoPlace): number {
  return place.choice ? path.steps.length - 1 : branchIndex(path);
}

/** The place as shown: the step kept within what can be shown. */
export function shownPlace(path: DemoPath, place: DemoPlace): DemoPlace {
  return { choice: place.choice, step: Math.max(0, Math.min(place.step, lastStep(path, place))) };
}

/** One step on; none at fix round 1 before a choice (its cards choose) and none at the end. */
export function nextStep(path: DemoPath, place: DemoPlace): DemoPlace | null {
  const { choice, step } = shownPlace(path, place);
  if (step >= lastStep(path, { choice, step })) return null;
  return { choice, step: step + 1 };
}

/** One step back; back at fix round 1 or before it the choice is undone. */
export function backStep(path: DemoPath, place: DemoPlace): DemoPlace | null {
  const { choice, step } = shownPlace(path, place);
  if (step === 0) return null;
  return { choice: step - 1 <= branchIndex(path) ? null : choice, step: step - 1 };
}

/** The first step of a chosen path: the one after its fix round 1. */
export function chosenStart(chosen: DemoPath): DemoPlace {
  return { choice: chosen.choice, step: branchIndex(chosen) + 1 };
}

/** What a question step lets the visitor answer: every saved choice in round 1, else the saved answer. */
export function demoChoice(sketch: DemoSketch, path: DemoPath, place: DemoPlace): DemoChoice | null {
  const { choice, step } = shownPlace(path, place);
  if (!stepQuestion(path, step)) return null;
  const prepared = path.steps[step].answer ?? "";
  const branch = !choice && step === branchIndex(path);
  return { prepared, choices: branch ? sketch.paths : [prepared], branch };
}

/**
 * What an answer does: a saved round-1 choice opens its path, and any later answer moves on along the
 * saved path (the reader's questions go on with the saved answer; the cards only send that one).
 */
export function afterAnswer(
  sketch: DemoSketch,
  path: DemoPath,
  place: DemoPlace,
  answer: string,
): { choose: string } | { go: DemoPlace } | null {
  const allowed = demoChoice(sketch, path, place);
  if (!allowed) return null;
  if (allowed.branch) return allowed.choices.includes(answer) ? { choose: answer } : null;
  const next = nextStep(path, place);
  return next ? { go: next } : null;
}
