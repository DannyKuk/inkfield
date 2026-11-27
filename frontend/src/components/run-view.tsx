"use client";

import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { MapPanel } from "@/components/map-panel";
import { QuestionDialog } from "@/components/question-dialog";
import { RoundHistory } from "@/components/round-history";
import { StageTimeline } from "@/components/stage-timeline";
import { ThreePanel } from "@/components/three-panel";
import { createApi } from "@/lib/api";
import { normalizeQuestion } from "@/lib/question";
import { useRunEvents } from "@/lib/use-run-events";

// One run: the timeline and panels fill in as its events arrive.
export function RunView({ runId }: { runId: string }) {
  const run = useRunEvents(runId);
  const question = run.question ? normalizeQuestion(run.question) : null;
  // Keyed by question id, so each new question starts open and unsent.
  const [hidden, setHidden] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  async function answer(interruptId: string, text: string) {
    setSent(interruptId);
    setFailed(null);
    try {
      await createApi().answerRun(runId, interruptId, text);
    } catch {
      setSent(null);
      setFailed(interruptId);
    }
  }

  return (
    <>
      <AppShell
        timeline={
          <StageTimeline
            events={run.events}
            state={run.state}
            error={run.error}
            onAnswerQuestion={question ? () => setHidden(null) : undefined}
          />
        }
        map={<MapPanel runId={runId} events={run.events} />}
        viewer={<ThreePanel runId={runId} events={run.events} />}
        history={<RoundHistory runId={runId} events={run.events} />}
      />
      {question && (
        <QuestionDialog
          question={question}
          open={hidden !== question.interrupt_id}
          onOpenChange={(open) => setHidden(open ? null : question.interrupt_id)}
          sending={sent === question.interrupt_id}
          failed={failed === question.interrupt_id}
          onAnswer={(text) => void answer(question.interrupt_id, text)}
        />
      )}
    </>
  );
}
