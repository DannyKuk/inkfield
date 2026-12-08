import type {
  Check,
  FixRoundQuestion,
  LayoutCheck,
  LeftOutInk,
  Playtest,
  Question,
  RoundFrames,
  Rounds,
  Run,
  RunEvent,
  Scene,
} from "@/lib/api";
import type { Layout } from "@/lib/layout";

/** The public demo steps through saved runs only; the build sets it (NEXT_PUBLIC_DEMO=on). */
export function isDemo(): boolean {
  return process.env.NEXT_PUBLIC_DEMO === "on";
}

/** Reads "<this> to edit the map." where the editor says why it is locked. */
export const DEMO_LOCK = "This is a demo: run the app yourself";

/** The link back to the start page: a new map in the app, the saved runs in the demo. */
export function homeLabel(): string {
  return isDemo() ? "Saved runs" : "New map";
}

/** Where the seed's files are served from. */
export const DEMO_ROOT = "/demo";

export type DemoStepKind = "photo" | "question" | "read" | "check" | "playtest" | "result" | "scene";

/** One step: a cut into the path's events, with what was current at that point. */
export interface DemoStep {
  kind: DemoStepKind;
  /** How many of the path's events have come by this step. */
  cut: number;
  /** How many stage rows have ended by this step. */
  stages: number;
  version: number | null;
  check: number | null;
  playtest: number | null;
  /** On a question step: the answer the saved run gave. */
  answer?: string;
}

type Barriers = NonNullable<LayoutCheck["barriers"]>;

/** One saved run from the photo to the scene, for one choice in the branch round. */
export interface DemoPath {
  sketch: string;
  choice: string;
  run: Run;
  events: RunEvent[];
  steps: DemoStep[];
  layouts: Record<string, Layout>;
  checks: Record<string, Check>;
  playtests: Record<string, Playtest>;
  rounds: Record<string, Rounds>;
  /** Keyed `<layout version>/<round id>`. */
  frames: Record<string, RoundFrames>;
  /** Each card's After map's barriers, by question and option id. */
  barriers: Record<string, Record<string, Barriers>>;
  scene: Scene;
  left_out: LeftOutInk[];
  /** The fix round where the visitor chooses; set on load from the sketch's index entry. */
  branch_round: number;
}

export interface DemoSketch {
  id: string;
  title: string;
  note: string;
  /** The photo as uploaded, for the start page. */
  photo: string;
  /** The branch round's choices in card order, skip last. */
  choices: string[];
  /** The choices that have a saved path. */
  paths: string[];
  /** The fix round where the visitor chooses: the first one with a card. */
  branch_round: number;
}

export interface DemoIndex {
  sketches: DemoSketch[];
}

/** What the branch round offers a sketch's visitor, in a line. */
export function branchText(round: number, cards: number): string {
  if (cards === 0) return `Fix round ${round} finds no safe change, so Skip is its only way on.`;
  return `Fix round ${round}: ${cards} ${cards === 1 ? "card" : "cards"} or Skip, each with its own saved result.`;
}

/** The question a step shows, if it is a question step. */
export function stepQuestion(path: DemoPath, index: number): Question | null {
  const step = path.steps[index];
  if (step?.kind !== "question") return null;
  const event = path.events[step.cut - 1];
  return event?.event === "question" ? event.data : null;
}

/** The step where the visitor picks the path: the branch round's question. */
export function branchIndex(path: DemoPath): number {
  const found = path.steps.findIndex((_, i) => {
    const question = stepQuestion(path, i);
    return question?.kind === "fix_round" && question.round === path.branch_round;
  });
  return found < 0 ? path.steps.length - 1 : found;
}

/** The run as the API would have answered at this step. */
export function stepRun(path: DemoPath, index: number): Run {
  const step = path.steps[index];
  const last = index === path.steps.length - 1;
  const stages = path.run.stages.slice(0, step.stages);
  const question = stepQuestion(path, index);
  return {
    ...path.run,
    status: last ? "done" : question ? "waiting" : step.cut === 0 ? "queued" : "running",
    stage: stages.at(-1)?.stage ?? null,
    question,
    layout: step.version ? (path.layouts[String(step.version)] ?? null) : null,
    versions: path.run.versions.filter((v) => step.version !== null && v.version <= step.version),
    stages,
    cost_usd: stages.reduce((sum, s) => sum + s.cost_usd, 0),
  };
}

/** The branch round's question of a path. */
export function branchQuestion(path: DemoPath): FixRoundQuestion | null {
  const question = stepQuestion(path, branchIndex(path));
  return question?.kind === "fix_round" ? (question as FixRoundQuestion) : null;
}

/** A branch-round choice in words, e.g. "Card 1: Move spawn A ..." or "Skip round 2". */
export function choiceLabel(path: DemoPath, choice: string): string {
  const question = branchQuestion(path);
  const at = question?.options.findIndex((o) => o.id === choice) ?? -1;
  if (question && at >= 0) return `Card ${at + 1}: ${question.options[at].label}`;
  return `Skip round ${path.branch_round}`;
}

const pct = (rate: number | null | undefined) => (rate == null ? "not measured" : `${(rate * 100).toFixed(1)}%`);

function mustFailing(check: Check | undefined): number {
  return check ? check.rules.filter((r) => r.kind === "must" && !r.passed).length : 0;
}

function checkLine(check: Check | undefined): string {
  const failing = mustFailing(check);
  if (!check) return "";
  return failing ? `${failing} must ${failing === 1 ? "rule fails" : "rules fail"}` : "every must rule holds";
}

function botsLine(playtest: Playtest | undefined): string {
  if (!playtest) return "";
  return `the bots find it ${playtest.fair ? "fair" : "unfair"} (${pct(playtest.spawn_a_win_rate)} over both arrangements)`;
}

// "<lead>3 must rules fail, and the bots find it fair (…)"; empty when neither is known.
function facts(check: Check | undefined, playtest: Playtest | undefined, lead: string): string {
  const parts = [checkLine(check), botsLine(playtest)].filter(Boolean);
  return parts.length ? lead + parts.join(", and ") : "";
}

const upper = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** The demo bar's line for a step: what it shows, then what comes next. */
export function stepText(path: DemoPath, index: number): { title: string; text: string } {
  const step = path.steps[index];
  const check = step.check ? path.checks[String(step.check)] : undefined;
  const playtest = step.playtest ? path.playtests[String(step.playtest)] : undefined;
  const question = stepQuestion(path, index);
  switch (step.kind) {
    case "photo":
      return { title: "The photo the run starts from", text: "Next: Read turns the photo into a map in metres." };
    case "read":
      return { title: "Read: the map as read", text: "Walls, covers, both spawns and X, in metres. Next: Check measures the rules on it." };
    case "check":
      return { title: `Check: ${checkLine(check)}`, text: "The Plan sheet lists the rules, the failing ones first. Next: the bots play the map." };
    case "playtest":
      return {
        title: `Playtest: ${playtest?.rounds.toLocaleString("en") ?? ""} rounds a side`,
        text: `${upper(botsLine(playtest))}. Next: the fix rounds.`,
      };
    case "scene":
      return {
        title: "Scene: built in 3D",
        text: `The last map in two themes${facts(check, playtest, ": ")}. This is the end of this path.`,
      };
    case "result": {
      const asked = stepQuestion(path, index - 1);
      const round = asked && "round" in asked ? asked.round : null;
      const skipped = !asked || path.steps[index - 1].answer === asked.skip;
      if (skipped) {
        return {
          title: `Round ${round} skipped: the map stays v${step.version}`,
          text: "A skip changes nothing, so nothing is checked or played again. The next round starts on the same map.",
        };
      }
      return {
        title: `Round ${round} approved: map v${step.version}`,
        text: `Check and Playtest ran again${facts(check, playtest, ": ")}.`,
      };
    }
    case "question":
      if (question?.kind === "fix_round") {
        const q = question as FixRoundQuestion;
        const branch = branchIndex(path);
        const none = !q.options.length;
        const noSafe = "Nothing this round may change makes the map better, so Skip goes on.";
        if (index === branch) {
          if (none) return { title: `Fix round ${q.round} of ${q.rounds}: no safe change`, text: noSafe };
          return { title: `Fix round ${q.round} of ${q.rounds}: your choice`, text: "Approve a card or skip. Each choice leads to its own saved result." };
        }
        const skip = step.answer === q.skip;
        if (index < branch) {
          const later = `You choose in round ${path.branch_round}.`;
          if (none) return { title: `Fix round ${q.round} of ${q.rounds}: no safe change`, text: `${noSafe} ${later}` };
          return { title: `Fix round ${q.round} of ${q.rounds}`, text: `The saved run ${skip ? "skips this round" : "approves the marked card"}. ${later}` };
        }
        return {
          title: `Fix round ${q.round} of ${q.rounds}`,
          text: skip ? "The saved path skips this round." : "From here the demo follows one saved path: approve the marked card.",
        };
      }
      if (question?.kind === "openings") {
        return { title: "Openings: low fences?", text: "The map's edge has gaps. The saved path keeps them open." };
      }
      return { title: "Read asks you a question", text: "The reader isn't sure about part of the sketch. The saved answer is picked; send it to go on." };
  }
}
