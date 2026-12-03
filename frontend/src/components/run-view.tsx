"use client";

import { useCallback, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { EditTakeover } from "@/components/edit-takeover";
import { FixProgress } from "@/components/fix-progress";
import { BotsPanel, MapPanel } from "@/components/map-panel";
import { QuestionDialog } from "@/components/question-dialog";
import { RoundHistory } from "@/components/round-history";
import { StageDetails } from "@/components/stage-details";
import { StageTimeline } from "@/components/stage-timeline";
import { ThreePanel } from "@/components/three-panel";
import { createApi } from "@/lib/api";
import { editLock } from "@/lib/editor/edit-lock";
import { deriveFixRound } from "@/lib/fix-progress";
import { normalizeQuestion } from "@/lib/question";
import { useRunEvents } from "@/lib/use-run-events";
import { useRunResults } from "@/lib/use-run-results";
import { useStopFixing } from "@/lib/use-stop-fixing";

// One run: the timeline and sheets fill in as its events arrive.
export function RunView({ runId }: { runId: string }) {
  const run = useRunEvents(runId);
  const results = useRunResults(runId, run.events);
  const question = run.question ? normalizeQuestion(run.question) : null;
  // Keyed by question id, so each new question starts open and unsent.
  const [hidden, setHidden] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [openStage, setOpenStage] = useState<string | null>(null); // the stage whose details are open
  const [editBase, setEditBase] = useState<number | null>(null); // the layout version the editor opened on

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
  const lockReason = editLock(question);
  const editing = editBase !== null && !!results.layout.data;

  // The editor takes the screen: the stage details close, and stay closed.
  const startEdit = (version: number) => {
    setOpenStage(null);
    setEditBase(version);
  };
  const closeStage = useCallback(() => setOpenStage(null), []);

  return (
    <>
      <AppShell
        timeline={
          <>
            <StageTimeline
              events={run.events}
              state={run.state}
              error={run.error}
              onAnswerQuestion={question && !stop.hideQuestion ? () => setHidden(null) : undefined}
              stopping={stop.hideQuestion}
              openStage={openStage}
              onOpenStage={editing ? undefined : setOpenStage}
            />
            {fixRound && <FixProgress view={fixRound} stopping={stop.requested} onStop={stop.request} onKeep={stop.cancel} />}
            {/* After Fix progress, so the open panel floats below its Stop button, not over it. */}
            <StageDetails runId={runId} events={run.events} results={results} open={editing ? null : openStage} onClose={closeStage} />
          </>
        }
        viewer={<ThreePanel runId={runId} events={run.events} />}
        plan={<MapPanel events={run.events} results={results} lockReason={lockReason} onEdit={startEdit} />}
        bots={<BotsPanel events={run.events} results={results} />}
        history={<RoundHistory runId={runId} events={run.events} />}
        takeover={
          editing ? (
            <EditTakeover
              runId={runId}
              events={run.events}
              results={results}
              baseVersion={editBase}
              lockReason={lockReason}
              onClose={() => setEditBase(null)}
              onSaved={run.reopen}
            />
          ) : undefined
        }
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
