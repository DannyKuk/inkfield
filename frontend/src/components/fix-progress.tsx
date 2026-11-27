import { useState } from "react";
import { CheckIcon, CircleIcon, LoaderCircleIcon } from "lucide-react";
import { StopFixingDialog } from "@/components/stop-fixing-dialog";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Progress, ProgressLabel, ProgressValue } from "@/components/ui/progress";
import { KIND_NAME, type FixPhase, type FixRoundView } from "@/lib/fix-progress";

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
  if (view.option && view.options) parts.push(`option ${view.option} of ${view.options}`);
  if (view.botDone !== null && view.botTotal) parts.push(`${view.botDone} of ${view.botTotal} bot rounds`);
  // The bots play the options side by side, so the count moves each time an option finishes.
  if (view.botDone === 0) parts.push("counts up as each option finishes");
  return parts.join(", ");
}

/** What the working fix round is doing, with Stop fixing. */
export function FixProgress({
  view,
  stopping,
  onStop,
  onKeep,
}: {
  view: FixRoundView;
  stopping: boolean;
  /** Called once the user has confirmed. */
  onStop: () => void;
  /** Undoes Stop fixing while the round still runs. */
  onKeep: () => void;
}) {
  const at = PHASES.findIndex((p) => p.key === view.phase);
  const title = view.round
    ? `Fix round ${view.round} of ${view.rounds}${view.kind ? `: ${KIND_NAME[view.kind]}` : ""}`
    : "Fix round starting";
  const percent = Math.round(view.progress * 100);
  const [confirming, setConfirming] = useState(false);

  return (
    <Card size="sm" aria-label="Fix round progress" className="gap-3 px-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <h2 className="text-sm font-medium">{title}</h2>
        {view.round !== null && (
          <p className="text-xs text-muted-foreground">
            {view.round - 1} of {view.rounds} rounds done
          </p>
        )}
      </div>

      <ol className="grid gap-2 sm:grid-cols-3">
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
                <CheckIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
              ) : state === "active" ? (
                <LoaderCircleIcon className="mt-0.5 size-4 shrink-0 animate-spin" aria-hidden />
              ) : (
                <CircleIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
              )}
              <span className={state === "waiting" ? "text-muted-foreground" : undefined}>
                {phase.name}
                {text && <span className="block text-xs text-muted-foreground">{text}</span>}
              </span>
            </li>
          );
        })}
      </ol>

      <Progress value={percent} aria-label="Fix round progress">
        <ProgressLabel className="sr-only">Round progress</ProgressLabel>
        <ProgressValue className="ml-0 text-xs" />
      </Progress>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <p role="status" className="text-xs text-muted-foreground">
          {stopping
            ? "Stopping after this round. It still runs to its end."
            : "The options appear together when the round is done."}
        </p>
        {stopping ? (
          <Button size="sm" variant="outline" onClick={onKeep}>
            Keep fixing
          </Button>
        ) : (
          <Button size="sm" variant="outline" onClick={() => setConfirming(true)}>
            Stop fixing
          </Button>
        )}
      </div>
      <StopFixingDialog
        open={confirming}
        onOpenChange={setConfirming}
        onConfirm={() => {
          setConfirming(false);
          onStop();
        }}
      />
    </Card>
  );
}
