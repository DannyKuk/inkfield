"use client";

import { AppShell } from "@/components/app-shell";
import { StageTimeline } from "@/components/stage-timeline";
import { useRunEvents } from "@/lib/use-run-events";

// One run: the timeline and panels fill in as its events arrive.
export function RunView({ runId }: { runId: string }) {
  const run = useRunEvents(runId);
  return (
    <AppShell
      timeline={<StageTimeline events={run.events} state={run.state} error={run.error} />}
    />
  );
}
