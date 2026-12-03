import type { FixProgress, FixRoundKind, RunEvent } from "@/lib/api";

export type FixPhase = FixProgress["phase"];

export interface FixRoundView {
  /** Null until the first progress event of the round. */
  round: number | null;
  rounds: number | null;
  kind: FixRoundKind | null;
  phase: FixPhase;
  /** How many options the bots test, known from the testing phase on. */
  ideas: number | null;
  option: number | null;
  options: number | null;
  botDone: number | null;
  botTotal: number | null;
  /** 0 to 1 over the whole round. */
  progress: number;
  /** The newest lines of what the agent is doing, oldest first. */
  lines: string[];
  /** Lines seen this round: it changes with each new line, even a repeated one. */
  lineCount: number;
}

/** How many lines the view keeps. */
export const KEPT_LINES = 4;

export const KIND_NAME: Record<FixRoundKind, string> = {
  spawns: "Spawns",
  objective: "Objective",
  obstacles: "Cover",
  structure: "Structure",
};

const isFixProgress = (data: { stage: string }): data is FixProgress => "phase" in data;

/**
 * The fix round that is working, or null when none is: it runs from its first event until its
 * question (or the end of the run), so the strip hands over to the cards in one step.
 */
export function deriveFixRound(events: readonly RunEvent[]): FixRoundView | null {
  let view: FixRoundView | null = null;
  for (const event of events) {
    switch (event.event) {
      case "stage_started":
        if (event.data.stage === "propose_fixes") {
          view = {
            round: null,
            rounds: null,
            kind: null,
            phase: "ideas",
            ideas: null,
            option: null,
            options: null,
            botDone: null,
            botTotal: null,
            progress: 0,
            lines: [],
            lineCount: 0,
          };
        } else if (event.data.stage !== "approve") {
          view = null;
        }
        break;
      case "progress":
        if (view && event.data.stage === "propose_fixes" && isFixProgress(event.data)) {
          const d = event.data;
          view = {
            round: d.round,
            rounds: d.rounds,
            kind: d.round_kind,
            phase: d.phase,
            ideas: d.phase === "testing" ? d.options : view.ideas,
            option: d.option,
            options: d.options,
            botDone: d.bot_rounds_done,
            botTotal: d.bot_rounds_total,
            progress: Math.min(1, Math.max(0, d.progress)),
            lines: d.line ? [...view.lines, d.line].slice(-KEPT_LINES) : view.lines,
            lineCount: d.line ? view.lineCount + 1 : view.lineCount,
          };
        }
        break;
      case "question":
      case "edited":
      case "error":
      case "finished":
        view = null;
        break;
      case "stage_finished":
        break;
    }
  }
  return view;
}
