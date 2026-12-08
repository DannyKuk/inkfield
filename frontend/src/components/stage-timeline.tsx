import { Check, LoaderCircle, Minus, Square, X } from "lucide-react";
import Link from "next/link";
import { useContext } from "react";
import { homeLabel } from "@/lib/demo";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants, Button } from "@/components/ui/button";
import { Progress, ProgressLabel } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import type { ApiError, RunEvent } from "@/lib/api";
import { StripContext } from "@/lib/model-clearance";
import { deriveTimeline, type StageStatus, type StageView } from "@/lib/run-stages";
import { canOpen, STAGE_PANEL_ID, stageButtonId } from "@/lib/stage-details";
import type { StreamState } from "@/lib/use-run-events";
import { cn } from "@/lib/utils";

const LABEL: Record<StageStatus, string> = {
  not_started: "Not started",
  running: "Running",
  waiting: "Needs you",
  done: "Done",
  skipped: "Skipped",
  failed: "Failed",
  stopped: "Stopped",
};

// Graph stage names in plain words, for the error message.
const GRAPH_NAME: Record<string, string> = {
  read: "Read",
  check: "Check",
  playtest: "Playtest",
  propose_fixes: "Fix rounds",
  approve: "Fix rounds",
  apply: "Fix rounds",
  scene: "Scene",
};

// A line under the stages: a small card, since the strip floats over the model.
const NOTE = "border border-foreground bg-card px-2.5 py-1 shadow-sheet-sm";

function NewMapLink() {
  return (
    <Link href="/" className={buttonVariants({ variant: "outline", size: "sm" })}>
      {homeLabel()}
    </Link>
  );
}

// The dot on the ruled line: filled ink when done, a ring while it runs or waits, red when it failed.
function Dot({ status }: { status: StageStatus }) {
  const icon = "size-3 stroke-[3]";
  return (
    <span
      aria-hidden
      className={cn(
        "relative z-10 grid size-5.5 place-items-center rounded-full border-[1.5px] bg-card",
        status === "done" && "border-foreground bg-foreground text-card",
        (status === "running" || status === "waiting") && "border-primary text-primary",
        (status === "failed" || status === "stopped") && "border-destructive text-destructive",
        status === "failed" && "bg-destructive text-card",
        (status === "not_started" || status === "skipped") && "border-dashed border-muted-foreground text-muted-foreground",
      )}
    >
      {status === "done" && <Check className={icon} />}
      {status === "running" && <LoaderCircle className={cn(icon, "animate-spin motion-reduce:animate-none")} />}
      {status === "waiting" && <span className="font-heading text-xs font-bold leading-none">?</span>}
      {status === "failed" && <X className={icon} />}
      {status === "stopped" && <Square className="size-2 fill-current" />}
      {status === "skipped" && <Minus className={icon} />}
    </span>
  );
}

// The short pencil note under a stage's name; the full sentence is for screen readers and the tooltip.
function shortNote(stage: StageView, stopping?: boolean): string {
  const rounds = stage.key === "fix" && /round|fence|fix applied/.test(stage.note);
  switch (stage.status) {
    case "running":
      if (rounds) return stage.note.replace(/ done so far$/, " so far").toLowerCase();
      return stage.progress === null ? "running" : `${Math.round(stage.progress * 100)}%`;
    case "waiting":
      return stopping ? "stopping" : "needs you";
    case "done":
      return rounds ? stage.note.replace(/ done$/, "").toLowerCase() : "done";
    case "skipped":
      return "not needed";
    case "failed":
      return rounds ? `failed, ${stage.note.replace(/ done$/, "")}` : "failed";
    case "stopped":
      return "stopped";
    default:
      return "";
  }
}

// A finished stage is a button that opens its details; the others are plain.
function StageFace({
  stage,
  open,
  onToggle,
  children,
}: {
  stage: StageView;
  open: boolean;
  onToggle?: () => void;
  children: React.ReactNode;
}) {
  const face = "flex w-full flex-col items-center gap-0.5 text-center";
  if (!onToggle) return <div className={face}>{children}</div>;
  return (
    <button
      type="button"
      id={stageButtonId(stage.key)}
      aria-expanded={open}
      aria-controls={open ? STAGE_PANEL_ID : undefined}
      onClick={onToggle}
      onKeyDown={(e) => e.key === "Escape" && open && onToggle()}
      className="group/stage flex w-full cursor-pointer flex-col items-center gap-0.5 rounded-sm text-center outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&[aria-expanded=true]_.font-heading]:underline [&:hover_.font-heading]:underline"
    >
      {children}
    </button>
  );
}

interface StageTimelineProps {
  events: readonly RunEvent[];
  state: StreamState;
  /** Why the run cannot be followed (e.g. it does not exist). */
  error?: ApiError | null;
  /** Reopens the question dialog; shown under the strip while the run waits. */
  onAnswerQuestion?: () => void;
  /** The waiting question is being answered with Stop fixing; say so instead of asking. */
  stopping?: boolean;
  /** The stage whose details are open; with `onOpenStage`, finished stages become buttons that open them. */
  openStage?: string | null;
  onOpenStage?: (key: string | null) => void;
}

/** The five stages on a ruled line, with live status drawn from the run's events. */
export function StageTimeline({ events, state, error, onAnswerQuestion, stopping, openStage, onOpenStage }: StageTimelineProps) {
  const { set: setStrip } = useContext(StripContext);
  if (state === "failed") {
    return (
      <Alert variant="destructive" className="pointer-events-auto max-w-xl">
        <AlertTitle>{"This run can't be shown"}</AlertTitle>
        <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
          {error?.code === "run_not_found" ? "We can't find this run." : "The server couldn't be reached."}
          <NewMapLink />
        </AlertDescription>
      </Alert>
    );
  }

  const timeline = deriveTimeline(events);
  const connecting = events.length === 0 && (state === "connecting" || state === "idle");
  const asking = timeline.questionPending && onAnswerQuestion;
  const status = (key: string) => timeline.stages.find((s) => s.key === key)?.status;
  // The first stage still to come, while nothing runs, waits or failed.
  const busy = timeline.stages.some((s) => ["running", "waiting", "failed", "stopped"].includes(s.status));
  const next = busy || timeline.finished ? -1 : timeline.stages.findIndex((s) => s.status === "not_started");
  const drawn = status("read") === "skipped" && ["not_started", "running"].includes(status("playtest") ?? "");

  return (
    // Only the cards take clicks: the strip floats over the model, and drags beside it must orbit.
    <div className="pointer-events-none flex w-full max-w-[var(--strip-w,36rem)] flex-col items-center gap-2 *:pointer-events-auto">
      <nav ref={setStrip} aria-label="Stages" className="max-w-full border border-foreground bg-card shadow-sheet">
        {/* relative: the sr-only labels are absolute and would otherwise sit outside this scroll box */}
        <ol className="relative flex overflow-x-auto px-2 py-2.5">
          {timeline.stages.map((stage, i) => (
            <li
              key={stage.key}
              data-status={stage.status}
              title={stage.note}
              className={cn(
                "relative flex w-23 shrink-0 flex-col items-center gap-0.5 px-1 text-center",
                // The ruled line between two dots.
                i > 0 && "before:absolute before:top-[11px] before:right-1/2 before:-left-1/2 before:h-px before:bg-foreground",
              )}
            >
              {connecting ? (
                <>
                  <Skeleton className="size-5.5 rounded-full" />
                  <Skeleton className="mt-1 h-2.5 w-12" />
                </>
              ) : (
                <>
                  <StageFace
                    stage={stage}
                    open={openStage === stage.key}
                    onToggle={onOpenStage && canOpen(stage.status) ? () => onOpenStage(openStage === stage.key ? null : stage.key) : undefined}
                  >
                    <Dot status={stage.status} />
                    <span
                      className={cn(
                        "mt-1 font-heading text-sm leading-tight font-semibold",
                        (stage.status === "not_started" || stage.status === "skipped") && "font-medium text-muted-foreground",
                      )}
                    >
                      {stage.name}
                    </span>
                    <span
                      aria-hidden
                      className={cn(
                        "font-mono text-[11px] leading-tight text-muted-foreground",
                        stage.status === "waiting" && "font-semibold text-primary",
                        (stage.status === "failed" || stage.status === "stopped") && "text-destructive",
                      )}
                    >
                      {i === next ? "next" : shortNote(stage, stopping)}
                    </span>
                    <span className="sr-only">
                      {stopping && stage.status === "waiting" ? "Stopping" : LABEL[stage.status]}. {stage.note}
                    </span>
                  </StageFace>
                  {stage.status === "running" && stage.progress !== null && (
                    <Progress
                      value={Math.round(stage.progress * 100)}
                      aria-label={`${stage.name} progress`}
                      className="mt-0.5 w-16"
                    >
                      <ProgressLabel className="sr-only">{stage.name} progress</ProgressLabel>
                    </Progress>
                  )}
                </>
              )}
            </li>
          ))}
        </ol>
      </nav>

      {connecting && (
        <p role="status" className={cn(NOTE, "flex items-center gap-1.5 font-mono text-xs text-muted-foreground")}>
          <LoaderCircle aria-hidden className="size-3.5 animate-spin motion-reduce:animate-none" />
          Connecting to the run…
        </p>
      )}
      {!connecting && events.length === 0 && state !== "reconnecting" && (
        <p className={cn(NOTE, "text-sm text-muted-foreground")}>The run was just created. Read starts in a moment.</p>
      )}
      {drawn && <p className={cn(NOTE, "text-sm text-muted-foreground")}>You drew this map, so there was nothing to read.</p>}

      {asking && !stopping && (
        <div className={cn(NOTE, "flex flex-wrap items-center justify-center gap-x-3 gap-y-1")}>
          <span className="ink-text text-base">the run waits for one answer</span>
          <Button size="sm" onClick={onAnswerQuestion}>
            Answer question
          </Button>
        </div>
      )}

      {state === "reconnecting" && (
        <p role="status" className={cn(NOTE, "flex items-center gap-1.5 font-mono text-xs text-muted-foreground")}>
          <LoaderCircle aria-hidden className="size-3.5 animate-spin motion-reduce:animate-none" />
          Connection lost, reconnecting…
        </p>
      )}

      {timeline.error && (
        <Alert variant="destructive">
          <AlertTitle>
            {timeline.error.stage
              ? `${GRAPH_NAME[timeline.error.stage] ?? timeline.error.stage} stopped with an error`
              : "The run stopped with an error"}
          </AlertTitle>
          <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
            {timeline.error.message}
            <NewMapLink />
          </AlertDescription>
        </Alert>
      )}

      {timeline.stoppedAs && (
        <Alert>
          <AlertTitle>The run stopped before it finished</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
            {timeline.stoppedAs === "queued"
              ? "This map was never started."
              : "The server stopped working on this map."}{" "}
            Start a new map to try again.
            <NewMapLink />
          </AlertDescription>
        </Alert>
      )}
    </div>
  );
}
