import type { RunEvent, RunStatus } from "@/lib/api";

export type StageStatus = "not_started" | "running" | "waiting" | "done" | "failed" | "stopped";

export interface StageView {
  key: string;
  name: string;
  note: string;
  status: StageStatus;
  /** 0 to 1 while the stage reports it, else null. */
  progress: number | null;
}

export interface Timeline {
  stages: StageView[];
  /** The error message and the graph stage that failed, if the run failed. */
  error: { message: string; stage: string | null } | null;
  /** Set when the run ended without finishing (a crash or never started). */
  stoppedAs: RunStatus | null;
  finished: boolean;
}

// The five stages of the timeline and the graph stages behind each.
const STAGES = [
  { key: "read", name: "Read", note: "Reads your sketch", graph: ["read"] },
  { key: "check", name: "Check", note: "Checks the map rules", graph: ["check"] },
  { key: "playtest", name: "Playtest", note: "Bots play the map", graph: ["playtest"] },
  {
    key: "fix",
    name: "Fix rounds",
    note: "Fixes you approve",
    graph: ["propose_fixes", "approve", "apply"],
  },
  { key: "scene", name: "Scene", note: "Builds the 3D map", graph: ["scene"] },
] as const;

type Graph = { status: Exclude<StageStatus, "not_started">; progress: number | null };

/** What each stage is doing, from the events seen so far (the stream is the run's whole history). */
export function deriveTimeline(events: readonly RunEvent[]): Timeline {
  const graph = new Map<string, Graph>();
  let current: string | null = null; // the stage started last and not finished since
  let error: Timeline["error"] = null;
  let stoppedAs: RunStatus | null = null;
  let finished = false;

  for (const event of events) {
    switch (event.event) {
      case "stage_started":
        graph.set(event.data.stage, { status: "running", progress: null });
        current = event.data.stage;
        break;
      case "progress": {
        const stage = graph.get(event.data.stage);
        if (stage) stage.progress = clamp(event.data.progress);
        break;
      }
      case "stage_finished":
        graph.set(event.data.stage, { status: "done", progress: null });
        if (current === event.data.stage) current = null;
        break;
      case "error": {
        const stage = event.data.stage ?? current;
        error = { message: event.data.message, stage };
        if (stage) graph.set(stage, { status: "failed", progress: null });
        break;
      }
      case "finished":
        finished = event.data.status === "done";
        if (!finished) stoppedAs = event.data.status;
        break;
      case "question":
        break;
    }
  }

  const waiting = events.at(-1)?.event === "question" ? current : null;
  if (waiting) graph.set(waiting, { status: "waiting", progress: null });
  if (stoppedAs && current && graph.get(current)?.status === "running") {
    graph.set(current, { status: "stopped", progress: null });
  }

  return {
    stages: STAGES.map(({ key, name, note, graph: parts }) => {
      const seen = parts.flatMap((part) => graph.get(part) ?? []);
      const first = (status: StageStatus) => seen.find((part) => part.status === status);
      const status =
        (["failed", "waiting", "stopped", "running"] as const).find(first) ??
        (seen.length ? "done" : "not_started");
      return { key, name, note, status, progress: first("running")?.progress ?? null };
    }),
    error,
    stoppedAs,
    finished,
  };
}

const clamp = (value: number) => Math.min(1, Math.max(0, value));
