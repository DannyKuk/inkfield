"use client";

import { useCallback, useRef, useState, type ReactNode } from "react";
import { AppShell } from "@/components/app-shell";
import { EditTakeover } from "@/components/edit-takeover";
import { FixProgress } from "@/components/fix-progress";
import { FixRoundPill } from "@/components/fix-round-pill";
import { BotsPanel, MapPanel } from "@/components/map-panel";
import { QuestionDialog } from "@/components/question-dialog";
import { RoundHistory } from "@/components/round-history";
import { StageDetails } from "@/components/stage-details";
import { StageTimeline } from "@/components/stage-timeline";
import { ThreePanel } from "@/components/three-panel";
import { NotFoundPage } from "@/components/not-found-page";
import { RunDataNotice } from "@/components/sample-data-marker";
import { WatchRound } from "@/components/watch-round";
import type { ModelPreview } from "@/lib/card-preview";
import { RuleLightProvider } from "@/lib/rule-light";
import { WalkerProvider } from "@/lib/walker";
import { createApi, type FixRoundQuestion, type OpeningsQuestion } from "@/lib/api";
import { DEMO_LOCK, isDemo } from "@/lib/demo";
import { DemoChoiceContext, type DemoChoice } from "@/lib/demo-choice";
import { editLock } from "@/lib/editor/edit-lock";
import { deriveFixRound } from "@/lib/fix-progress";
import { hasCards, normalizeQuestion } from "@/lib/question";
import { useRunEvents } from "@/lib/use-run-events";
import { useRunResults } from "@/lib/use-run-results";
import { useStopFixing } from "@/lib/use-stop-fixing";

/** What the demo adds to a saved run's step: its bar, its photo, its saved answers. */
export interface RunDemo {
  /** The step's line with Back and Next; it moves into the question's dialog while one is open. */
  bar: ReactNode;
  /** Shown in place of the model before the map is read. */
  photo?: string | null;
  choice: DemoChoice | null;
  /** An answer the demo can follow; nothing is sent. */
  onAnswer: (answer: string) => void;
  /** Over the model at the end of a path. */
  end?: ReactNode;
}

// One run: the timeline and sheets fill in as its events arrive.
export function RunView({ runId, demo }: { runId: string; demo?: RunDemo }) {
  const run = useRunEvents(runId);
  const results = useRunResults(runId, run.events);
  const data = results.layout.data;
  const locked = isDemo(); // a saved run: nothing is sent, nothing is edited
  const question = run.question ? normalizeQuestion(run.question) : null;
  // Keyed by question id, so each new question starts open and unsent.
  const [hidden, setHidden] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [openStage, setOpenStage] = useState<string | null>(null); // the stage whose details are open
  const [editBase, setEditBase] = useState<number | null>(null); // the layout version the editor opened on
  const [preview, setPreview] = useState<ModelPreview | null>(null); // the fix card the 3D model shows After of
  const [kept, setKept] = useState<{ question: string; preview: ModelPreview; index: number } | null>(null); // a card's After sent to the map from the dialog
  const pillButton = useRef<HTMLButtonElement>(null);
  const [pickedRule, setPickedRule] = useState<number | null>(null); // shared by the rules sheet, the 2D map and the 3D notes
  const pickRule = useCallback((id: number) => setPickedRule((now) => (now === id ? null : id)), []);

  async function answer(interruptId: string, text: string): Promise<boolean> {
    if (demo) {
      demo.onAnswer(text);
      return true;
    }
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
  const lockReason = locked ? DEMO_LOCK : editLock(question);
  const editing = editBase !== null && !!results.layout.data;
  const dialogQuestion = question && !stop.hideQuestion ? question : null;
  const dialogShown = !!dialogQuestion && hidden !== dialogQuestion.interrupt_id;
  const roundQuestion = dialogQuestion && hasCards(dialogQuestion) ? dialogQuestion : null;
  // A round's cards, hidden to see the map, leave a pill on it that brings them back.
  const hiddenRound = roundQuestion && !dialogShown ? roundQuestion : null;
  const keptNow = hiddenRound && kept?.question === hiddenRound.interrupt_id ? kept : null;
  const showOptions = () => {
    setKept(null);
    setHidden(null);
  };
  // The editor and the round (its card or its dialog) take the screen: the stage details close, and stay closed.
  const roundShown = !!(roundQuestion || fixRound);
  if ((editing || roundShown) && openStage !== null) setOpenStage(null);
  const blocked = editing || roundShown;
  const startEdit = (version: number) => {
    setOpenStage(null);
    setEditBase(version);
  };
  const closeStage = useCallback(() => setOpenStage(null), []);

  if (run.error?.code === "run_not_found") return <NotFoundPage />;

  return (
    <RuleLightProvider>
    <WalkerProvider>
      <AppShell
        notice={<RunDataNotice data={data} />}
        timeline={
          <>
            <StageTimeline
              events={run.events}
              state={run.state}
              error={run.error}
              // A hidden round leaves its own pill on the map, so the strip keeps its height; the editor covers the pill.
              onAnswerQuestion={dialogQuestion && !(roundQuestion && !editing) ? showOptions : undefined}
              stopping={stop.hideQuestion}
              openStage={openStage}
              onOpenStage={blocked ? undefined : setOpenStage}
            />
            {demo && !dialogShown && demo.bar}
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
          demo && !hiddenRound ? (
            demo.end
          ) : hiddenRound ? (
            <FixRoundPill
              question={hiddenRound as FixRoundQuestion | OpeningsQuestion}
              onShow={showOptions}
              showing={keptNow?.index ?? null}
              buttonRef={pillButton}
            />
          ) : fixRound && !dialogQuestion ? (
            <FixProgress runId={runId} view={fixRound} stopping={stop.requested} onStop={stop.request} onKeep={stop.cancel} />
          ) : undefined
        }
        viewer={
          demo?.photo ? (
            <DemoPhoto src={demo.photo} />
          ) : (
          <ThreePanel
            runId={runId}
            events={run.events}
            pickedRule={pickedRule}
            onPickRule={pickRule}
            preview={keptNow?.preview ?? (roundQuestion && dialogShown ? preview : null)}
            sceneFirst={!!demo}
          />
          )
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
        <DemoChoiceContext.Provider value={demo?.choice ?? null}>
        <QuestionDialog
          top={demo?.bar}
          question={dialogQuestion}
          runId={runId}
          open={dialogShown}
          onOpenChange={(open) => (open ? showOptions() : setHidden(dialogQuestion.interrupt_id))}
          sending={sent === dialogQuestion.interrupt_id}
          failed={failed === dialogQuestion.interrupt_id}
          onAnswer={(text) => {
            stop.cancel(); // the user's own answer replaces the kept click
            void answer(dialogQuestion.interrupt_id, text);
          }}
          onPreview={setPreview}
          onShowOnMap={
            editing ? undefined : (shown, index) => setKept({ question: dialogQuestion.interrupt_id, preview: shown, index })
          }
          returnFocus={pillButton}
          sampleData={data?.fix_rounds === "stub"}
        />
        </DemoChoiceContext.Provider>
      )}
    </WalkerProvider>
    </RuleLightProvider>
  );
}

// The demo's first step: the photo the run starts from, where the model will be.
function DemoPhoto({ src }: { src: string }) {
  return (
    <div className="flex size-full items-center justify-center bg-muted/40 p-6 pt-28 wide:px-[24rem] wide:pt-72">
      {/* A plain img: a saved file of the demo, any size. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt="The sketch photo the run starts from" className="max-h-full max-w-full border border-foreground bg-card object-contain shadow-sheet" />
    </div>
  );
}
