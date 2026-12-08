import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { CheckIcon, ChevronDownIcon, ChevronUpIcon, CircleIcon, LoaderCircleIcon } from "lucide-react";
import { StopFixingDialog } from "@/components/stop-fixing-dialog";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/sheet";
import { Progress, ProgressLabel, ProgressValue } from "@/components/ui/progress";
import { useMinimised } from "@/lib/use-minimised";
import { type FixPhase, type FixRoundView } from "@/lib/fix-progress";
import { roundTitle } from "@/lib/fix-round";

const PHASES: { key: FixPhase; name: string }[] = [
  { key: "ideas", name: "Ideas from the agent" },
  { key: "testing", name: "Testing with bots" },
  { key: "retest", name: "Re-test" },
];

type StepState = "done" | "active" | "waiting";

function detail(view: FixRoundView, phase: FixPhase, state: StepState): string {
  if (phase === "ideas") {
    return state === "done" && view.ideas ? `${view.ideas} ${view.ideas === 1 ? "idea" : "ideas"}` : "";
  }
  if (state !== "active") return ""; // the option counter belongs to the phase that is running
  const parts = [];
  // One after another there is a number; side by side (no number) the options are counted.
  if (view.option && view.options) parts.push(`option ${view.option} of ${view.options}`);
  else if (view.options) parts.push(`${view.options} ${view.options === 1 ? "option" : "options"}`);
  if (view.botDone !== null && view.botTotal) parts.push(`${view.botDone} of ${view.botTotal} bot rounds`);
  // The bots play the options side by side, so the count moves each time a part of an option finishes.
  if (view.botDone === 0) parts.push("counts up after each finished part");
  return parts.join(", ");
}

const SHOW_SECONDS_AFTER = 5;

/** Seconds since this line arrived; it is keyed by the line, so a new line starts it again. */
function Waited() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => clearInterval(timer);
  }, []);
  return seconds >= SHOW_SECONDS_AFTER ? <span className="ml-1 text-xs tabular-nums">{seconds} s</span> : null;
}

/** What the working fix round is doing, with Stop fixing. */
export function FixProgress({
  runId,
  view,
  stopping,
  onStop,
  onKeep,
}: {
  runId: string;
  view: FixRoundView;
  stopping: boolean;
  /** Called once the user has confirmed. */
  onStop: () => void;
  /** Undoes Stop fixing while the round still runs. */
  onKeep: () => void;
}) {
  const at = PHASES.findIndex((p) => p.key === view.phase);
  const title = view.round ? roundTitle(view.round, view.rounds ?? view.round, view.kind) : "Fix round starting";
  const extra = view.round !== null && view.rounds !== null && view.round > view.rounds;
  const percent = Math.round(view.progress * 100);
  const [confirming, setConfirming] = useState(false);
  const [minimised, setMinimised] = useMinimised("fix-progress", runId);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const refocus = useRef(false);
  // The two views have different roots, so the toggle is a new element after a switch.
  useLayoutEffect(() => {
    if (refocus.current) toggleRef.current?.focus();
    refocus.current = false;
  }, [minimised]);
  const compact = `${view.round ? `Round ${view.round}` : "Fix round starting"}${at >= 0 ? ` · ${PHASES[at].name}` : ""}`;
  const toggle = (
    <Button
      ref={toggleRef}
      variant="ghost"
      size="sm"
      aria-expanded={!minimised}
      aria-label={minimised ? "Open fix round progress" : "Minimise fix round progress"}
      onClick={() => {
        refocus.current = true;
        setMinimised(!minimised);
      }}
    >
      {minimised ? <ChevronUpIcon aria-hidden /> : <ChevronDownIcon aria-hidden />}
    </Button>
  );
  const stopButton = stopping ? (
    <Button variant="outline" onClick={onKeep}>
      Keep fixing
    </Button>
  ) : (
    <Button variant="outline" onClick={() => setConfirming(true)}>
      Stop fixing
    </Button>
  );
  const dialog = (
    <StopFixingDialog
      open={confirming}
      onOpenChange={setConfirming}
      onConfirm={() => {
        setConfirming(false);
        onStop();
      }}
    />
  );

  if (minimised) {
    return (
      <section
        aria-label="Fix round progress"
        className="flex min-h-11 w-full items-center gap-2 border border-foreground bg-card px-3.5 py-1.5 text-card-foreground shadow-sheet"
      >
        <LoaderCircleIcon className="size-4 shrink-0 animate-spin text-primary" aria-hidden />
        <p role="status" className="mr-auto truncate text-sm font-medium">
          {compact}
          {stopping && <span className="font-normal text-muted-foreground"> · stopping after this round</span>}
        </p>
        {stopButton}
        {toggle}
        {dialog}
      </section>
    );
  }

  return (
    <Sheet
      title={title}
      meta={extra ? "the goal is met" : view.round !== null ? `${view.round - 1} of ${view.rounds} rounds done` : undefined}
      actions={toggle}
      className="w-full"
    >
      <div className="flex flex-col gap-3 p-3.5">
        <ol className="grid gap-3 sm:grid-cols-3">
          {PHASES.map((phase, i) => {
            const state: StepState = i < at ? "done" : i === at ? "active" : "waiting";
            const text = detail(view, phase.key, state);
            return (
              <li
                key={phase.key}
                data-phase={phase.key}
                data-state={state}
                aria-current={state === "active" ? "step" : undefined}
                className="flex items-start gap-2 text-sm"
              >
                {state === "done" ? (
                  <CheckIcon className="mt-0.5 size-4 shrink-0 text-ok" aria-hidden />
                ) : state === "active" ? (
                  <LoaderCircleIcon className="mt-0.5 size-4 shrink-0 animate-spin text-primary" aria-hidden />
                ) : (
                  <CircleIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                )}
                <span className={state === "waiting" ? "text-muted-foreground" : "font-medium"}>
                  {phase.name}
                  {text && <span className="block text-xs font-normal text-muted-foreground">{text}</span>}
                </span>
              </li>
            );
          })}
        </ol>

        {view.lines.length > 0 && (
          <ul aria-label="What the agent is doing" aria-live="polite" className="flex flex-col gap-1 text-sm">
            {view.lines.map((line, i) => {
              const newest = i === view.lines.length - 1;
              return (
                <li
                  key={view.lineCount - view.lines.length + i}
                  data-newest={newest ? "true" : undefined}
                  className={newest ? "font-medium" : "text-muted-foreground"}
                >
                  {line}
                  {newest && (
                    <span aria-hidden="true" className="text-muted-foreground">
                      <Waited key={view.lineCount} />
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        )}

        <Progress value={percent} aria-label="Fix round progress">
          <ProgressLabel className="sr-only">Round progress</ProgressLabel>
          <ProgressValue className="ml-0 text-xs" />
        </Progress>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t px-3.5 py-2.5">
        <p role="status" className={stopping ? "ink-text text-sm" : "text-sm text-muted-foreground"}>
          {stopping
            ? "Stopping after this round. It still runs to its end."
            : "The options appear together when the round is done."}
        </p>
        {stopButton}
      </div>
      {dialog}
    </Sheet>
  );
}
