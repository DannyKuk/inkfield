"use client";

import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { FixProgress } from "@/components/fix-progress";
import { MapPanel } from "@/components/map-panel";
import { QuestionDialog } from "@/components/question-dialog";
import { RoundHistory } from "@/components/round-history";
import { StageTimeline } from "@/components/stage-timeline";
import { ThreePanel } from "@/components/three-panel";
import { createApi } from "@/lib/api";
import { editLock } from "@/lib/editor/edit-lock";
import { deriveFixRound } from "@/lib/fix-progress";
import { normalizeQuestion } from "@/lib/question";
import { useRunEvents } from "@/lib/use-run-events";
import { useStopFixing } from "@/lib/use-stop-fixing";

// One run: the timeline and panels fill in as its events arrive.
export function RunView({ runId }: { runId: string }) {
  const run = useRunEvents(runId);
  const question = run.question ? normalizeQuestion(run.question) : null;
  // Keyed by question id, so each new question starts open and unsent.
  const [hidden, setHidden] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  async function answer(interruptId: string, text: string): Promise<boolean> {
    setSent(interruptId);
    setFailed(null);
    try {
      await createApi().answerRun(runId, interruptId, text);
      return true;
    } catch {
      setSent(null);
      setFailed(interruptId);
      return false;
    }
  }

  const stop = useStopFixing(runId, question, failed, answer);
  const fixRound = deriveFixRound(run.events);

  return (
    <>
      <AppShell
        timeline={
          <div className="flex flex-col gap-3">
            <StageTimeline
              events={run.events}
              state={run.state}
              error={run.error}
              onAnswerQuestion={question && !stop.hideQuestion ? () => setHidden(null) : undefined}
              stopping={stop.hideQuestion}
            />
            {fixRound && <FixProgress view={fixRound} stopping={stop.requested} onStop={stop.request} onKeep={stop.cancel} />}
          </div>
        }
        map={<MapPanel runId={runId} events={run.events} onSaved={run.reopen} lockReason={editLock(question)} />}
        viewer={<ThreePanel runId={runId} events={run.events} />}
        history={<RoundHistory runId={runId} events={run.events} />}
      />
      {question && !stop.hideQuestion && (
        <QuestionDialog
          question={question}
          runId={runId}
          open={hidden !== question.interrupt_id}
          onOpenChange={(open) => setHidden(open ? null : question.interrupt_id)}
          sending={sent === question.interrupt_id}
          failed={failed === question.interrupt_id}
          onAnswer={(text) => {
            stop.cancel(); // the user's own answer replaces the kept click
            void answer(question.interrupt_id, text);
          }}
        />
      )}
    </>
  );
}
