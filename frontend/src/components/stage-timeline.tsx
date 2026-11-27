import Link from "next/link";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { buttonVariants, Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Progress, ProgressLabel, ProgressValue } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import type { ApiError, RunEvent } from "@/lib/api";
import { deriveTimeline, type StageStatus } from "@/lib/run-stages";
import type { StreamState } from "@/lib/use-run-events";

const LABEL: Record<StageStatus, string> = {
  not_started: "Not started",
  running: "Running",
  waiting: "Needs you",
  done: "Done",
  failed: "Failed",
  stopped: "Stopped",
};

const VARIANT: Record<StageStatus, "default" | "secondary" | "outline" | "destructive"> = {
  not_started: "outline",
  running: "default",
  waiting: "default",
  done: "secondary",
  failed: "destructive",
  stopped: "destructive",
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

function NewMapLink() {
  return (
    <Link href="/" className={buttonVariants({ variant: "outline", size: "sm" })}>
      New map
    </Link>
  );
}

interface StageTimelineProps {
  events: readonly RunEvent[];
  state: StreamState;
  /** Why the run cannot be followed (e.g. it does not exist). */
  error?: ApiError | null;
  /** Reopens the question dialog; shown on the stage that waits. */
  onAnswerQuestion?: () => void;
  /** The waiting question is being answered with Stop fixing; say so instead of asking. */
  stopping?: boolean;
}

/** The five stages with live status, drawn from the run's events. */
export function StageTimeline({ events, state, error, onAnswerQuestion, stopping }: StageTimelineProps) {
  if (state === "failed") {
    return (
      <Alert variant="destructive">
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

  return (
    <div className="flex flex-col gap-3">
      <nav aria-label="Stages">
        {/* relative: the sr-only labels are absolute and would otherwise sit outside this scroll box */}
        <ol className="relative flex gap-3 overflow-x-auto p-0.5">
          {timeline.stages.map((stage, i) => (
            <li key={stage.key} className="min-w-40 flex-1">
              {connecting ? (
                <Skeleton className="h-24 w-full" />
              ) : (
                <Card size="sm" className="h-full gap-2 px-3" data-status={stage.status}>
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm font-medium">
                      <span className="text-muted-foreground">{i + 1}. </span>
                      {stage.name}
                    </p>
                    <Badge variant={VARIANT[stage.status]}>
                      {stopping && stage.status === "waiting" ? "Stopping" : LABEL[stage.status]}
                    </Badge>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {stage.key === "fix" && stage.status === "not_started" ? "Coming in M2" : stage.note}
                  </p>
                  {stage.status === "running" && (
                    <Progress
                      value={stage.progress === null ? null : Math.round(stage.progress * 100)}
                      aria-label={`${stage.name} progress`}
                    >
                      <ProgressLabel className="sr-only">{stage.name} progress</ProgressLabel>
                      {stage.progress !== null && <ProgressValue className="ml-0 text-xs" />}
                    </Progress>
                  )}
                  {stage.status === "waiting" && onAnswerQuestion && (
                    <Button size="sm" onClick={onAnswerQuestion}>
                      Answer question
                    </Button>
                  )}
                </Card>
              )}
            </li>
          ))}
        </ol>
      </nav>

      {timeline.questionPending && onAnswerQuestion && !timeline.stages.some((x) => x.status === "waiting") && (
        <Alert>
          <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
            The run is waiting for your answer.
            <Button size="sm" onClick={onAnswerQuestion}>
              Answer question
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {state === "reconnecting" && (
        <p role="status" className="text-sm text-muted-foreground">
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
