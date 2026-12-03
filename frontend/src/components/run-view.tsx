"use client";

import { useCallback, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { EditTakeover } from "@/components/edit-takeover";
import { FixProgress } from "@/components/fix-progress";
import { FixRoundCards } from "@/components/fix-round-cards";
import { BotsPanel, MapPanel } from "@/components/map-panel";
import { QuestionDialog } from "@/components/question-dialog";
import { RoundHistory } from "@/components/round-history";
import { StageDetails } from "@/components/stage-details";
import { StageTimeline } from "@/components/stage-timeline";
import { ThreePanel } from "@/components/three-panel";
import { WatchRound } from "@/components/watch-round";
import type { ModelPreview } from "@/lib/card-preview";
import { createApi, type FixRoundQuestion, type OpeningsQuestion } from "@/lib/api";
import { editLock } from "@/lib/editor/edit-lock";
import { deriveFixRound } from "@/lib/fix-progress";
import { inTray, normalizeQuestion } from "@/lib/question";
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
  const [preview, setPreview] = useState<ModelPreview | null>(null); // the fix card the 3D model shows After of
  const [pickedRule, setPickedRule] = useState<number | null>(null); // shared by the rules sheet, the 2D map and the 3D notes
  const pickRule = useCallback((id: number) => setPickedRule((now) => (now === id ? null : id)), []);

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
  // The editor covers the tray, so a round's question that arrives meanwhile opens as a dialog over it.
  const trayQuestion = question && inTray(question) && !editing && !stop.hideQuestion ? question : null;
  const dialogQuestion = question && !trayQuestion && !stop.hideQuestion ? question : null;
  // The editor and the tray (Stop fixing, the cards) take the screen: the stage details close, and stay closed.
  const trayShown = !!(trayQuestion || fixRound);
  if ((editing || trayShown) && openStage !== null) setOpenStage(null);
  const blocked = editing || trayShown;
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
              onAnswerQuestion={dialogQuestion ? () => setHidden(null) : undefined}
              stopping={stop.hideQuestion}
              openStage={openStage}
              onOpenStage={blocked ? undefined : setOpenStage}
            />
            <StageDetails
              runId={runId}
              events={run.events}
              results={results}
              open={blocked ? null : openStage}
              onClose={closeStage}
              watchRound={<WatchRound runId={runId} results={results} interrupt={question?.interrupt_id} />}
            />
          </>
        }
        tray={
          trayQuestion ? (
            <FixRoundCards
              key={trayQuestion.interrupt_id}
              question={trayQuestion as FixRoundQuestion | OpeningsQuestion}
              runId={runId}
              sending={sent === trayQuestion.interrupt_id}
              failed={failed === trayQuestion.interrupt_id}
              onAnswer={(text) => {
                stop.cancel(); // the user's own answer replaces the kept click
                void answer(trayQuestion.interrupt_id, text);
              }}
              onPreview={setPreview}
            />
          ) : fixRound ? (
            <FixProgress view={fixRound} stopping={stop.requested} onStop={stop.request} onKeep={stop.cancel} />
          ) : undefined
        }
        viewer={
          <ThreePanel
            runId={runId}
            events={run.events}
            pickedRule={pickedRule}
            onPickRule={pickRule}
            preview={trayQuestion ? preview : null}
          />
        }
        plan={
          <MapPanel
            events={run.events}
            results={results}
            lockReason={lockReason}
            onEdit={startEdit}
            picked={pickedRule}
            onPick={pickRule}
          />
        }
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
      {dialogQuestion && (
        <QuestionDialog
          question={dialogQuestion}
          runId={runId}
          open={hidden !== dialogQuestion.interrupt_id}
          onOpenChange={(open) => setHidden(open ? null : dialogQuestion.interrupt_id)}
          sending={sent === dialogQuestion.interrupt_id}
          failed={failed === dialogQuestion.interrupt_id}
          onAnswer={(text) => {
            stop.cancel(); // the user's own answer replaces the kept click
            void answer(dialogQuestion.interrupt_id, text);
          }}
        />
      )}
    </>
  );
}
