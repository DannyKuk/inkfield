"use client";

import { AppShell } from "@/components/app-shell";
import { StageTimeline } from "@/components/stage-timeline";

// One run: the timeline and panels fill in as its events arrive.
export function RunView({ runId }: { runId: string }) {
  void runId;
  return <AppShell timeline={<StageTimeline />} />;
}
