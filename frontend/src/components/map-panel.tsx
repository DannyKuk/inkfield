"use client";

import { useMemo, useState } from "react";
import { Map2d, MapLegend } from "@/components/map-2d";
import { MapEditor } from "@/components/map-editor";
import { RuleList } from "@/components/rule-list";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CardDescription } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { createApi, type Playtest, type RunEvent, type RunVersion } from "@/lib/api";
import { currentCheck, currentPlaytest, layoutProblem, rateText } from "@/lib/map-2d";
import { deriveTimeline } from "@/lib/run-stages";
import { useRunResults } from "@/lib/use-run-results";

const EMPTY = "The map appears here once the sketch is read.";
const LOADING_DRAWN = "Loading the map…";
const RUNNING = "Save once the run has finished or stopped";
const STALE = "The map changed since you opened the editor";

function Problem({ title, text, onRetry }: { title: string; text: string; onRetry?: () => void }) {
  return (
    <Alert variant="destructive">
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
        <span>{text}</span>
        {onRetry && (
          <Button variant="outline" size="sm" onClick={onRetry}>
            Try again
          </Button>
        )}
      </AlertDescription>
    </Alert>
  );
}

function BotsLine({ playtest }: { playtest: Playtest }) {
  return (
    <section aria-label="Bots" className="flex flex-col gap-1 text-sm">
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-medium">Bots</span>
        {playtest.fair ? (
          <Badge variant="secondary">fair</Badge>
        ) : (
          <Badge variant="outline">not fair</Badge>
        )}
        <span>
          Team A wins {rateText(playtest.normal.a_win_rate, playtest.normal.a_win_ci95)}, with the sides
          swapped {rateText(playtest.swapped.a_win_rate, playtest.swapped.a_win_ci95)}. {playtest.rounds}{" "}
          rounds each way.
        </span>
      </p>
      <p className="text-xs text-muted-foreground">
        Fair means every win share is 45 to 55% (rule 12). A relative comparison, not a prediction
        about real players.
      </p>
    </section>
  );
}

// The stage finished after the newest fix was applied or the map was edited (else a new run of it is still to come).
function stageAfterLastFix(events: readonly RunEvent[], stage: string): boolean {
  const last = (key: string) =>
    events.findLastIndex((e) => e.event === "stage_finished" && e.data.stage === key);
  const edited = events.findLastIndex((e) => e.event === "edited");
  return last(stage) > Math.max(last("apply"), last("apply_fence"), edited);
}

/** The 2D panel: the map from the layout, with the rule results and kill zones on it once they match it. */
export function MapPanel({
  runId,
  events,
  baseUrl,
  onSaved,
  lockReason,
}: {
  runId: string;
  events: readonly RunEvent[];
  baseUrl?: string;
  /** Why the map can't be edited now (an approval or a question waits); null or missing when it can. */
  lockReason?: string | null;
  /** Called after an edit was saved and the run went on, so the event stream can be opened again. */
  onSaved?: () => void;
}) {
  const results = useRunResults(runId, events, baseUrl);
  const timeline = useMemo(() => deriveTimeline(events), [events]);
  const [picked, setPicked] = useState<number | null>(null);
  const [editBase, setEditBase] = useState<number | null>(null); // the layout version the editor opened on
  const stage = (key: string) => timeline.stages.find((s) => s.key === key)?.status;

  const { layout } = results;
  if (!layout.data) {
    if (layout.failed) {
      return (
        <Problem
          title="The map couldn't be loaded"
          text="Check the connection and try again."
          onRetry={layout.retry}
        />
      );
    }
    const text = stage("read") === "skipped" ? LOADING_DRAWN : EMPTY; // a drawn map has no sketch
    const reading = layout.loading || stage("read") === "running" || stage("read") === "waiting";
    return reading ? (
      <div className="flex flex-1 flex-col gap-2" role="status" aria-label="Loading the map">
        <Skeleton className="aspect-4/3 w-full" />
        <CardDescription>{text}</CardDescription>
      </div>
    ) : (
      <div className="flex flex-1 items-center justify-center rounded-lg border border-dashed p-6 text-center">
        <CardDescription>{text}</CardDescription>
      </div>
    );
  }

  const problem = layoutProblem(layout.data.layout);
  if (problem) return <Problem title="The map couldn't be drawn" text={problem} />;

  const newest = layout.data.versions.reduce<RunVersion | null>(
    (top, v) => (!top || v.version > top.version ? v : top),
    null,
  );

  if (editBase !== null) {
    const api = createApi({ baseUrl });
    // A newer version (an applied fix) means these edits can never be saved; the user reopens on it instead.
    const stale = !!newest && newest.version > editBase;
    const running = !timeline.finished && !timeline.error && !timeline.stoppedAs;
    const saveLock = stale ? STALE : (lockReason ?? (running ? RUNNING : null));
    return (
      <div className="flex flex-col gap-3">
        {stale && (
          <Alert>
            <AlertTitle>{STALE}</AlertTitle>
            <AlertDescription>
              A fix was applied, so these edits can&apos;t be saved on it. They stay here for you to look at. To
              edit the new map, press Cancel, then Edit map.
            </AlertDescription>
          </Alert>
        )}
        <MapEditor
          layout={layout.data.layout}
          baseUrl={baseUrl}
          photoUrl={api.sketchUrl(runId)}
          onCancel={() => setEditBase(null)}
          restart={!!timeline.error || !!timeline.stoppedAs}
          lockReason={saveLock}
          onSave={async (edited) => {
            await api.saveLayout(runId, edited, editBase);
            setEditBase(null);
            onSaved?.();
          }}
        />
      </div>
    );
  }
  const check = currentCheck(results.check.data, layout.data.versions);
  // A check made on an older layout is waiting to be redone: no markers until it is.
  const checkFailed = stage("check") === "failed" || (results.check.failed && !check);
  // Check is done and nothing is on its way, yet its results are for another layout: say so.
  const outOfDate =
    !check && !checkFailed && stageAfterLastFix(events, "check") && stage("check") === "done" && !results.check.loading && !layout.loading;

  const playtest = currentPlaytest(results.playtest.data, layout.data.versions);
  const playtestFailed = stage("playtest") === "failed" || (results.playtest.failed && !playtest);
  const playtestOutOfDate =
    !playtest &&
    !playtestFailed &&
    stageAfterLastFix(events, "playtest") &&
    stage("playtest") === "done" &&
    !results.playtest.loading &&
    !layout.loading;
  // Bots are on their way: from the first rule check on, until the newest playtest has finished.
  const botsComing =
    results.playtest.loading ||
    (!timeline.stoppedAs &&
      !timeline.error &&
      !timeline.finished &&
      stage("check") !== "not_started" &&
      !stageAfterLastFix(events, "playtest"));

  return (
    <div className="flex flex-col gap-3">
      {layout.failed && (
        <Problem
          title="The map couldn't be refreshed"
          text="The map shown may be out of date."
          onRetry={layout.retry}
        />
      )}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">
          {newest && newest.version > 1 ? `Map version ${newest.version}: ${newest.note}` : null}
        </p>
        <div className="flex items-center gap-2">
          {lockReason && (
            <span id="edit-locked" className="text-xs text-muted-foreground">
              {lockReason}
            </span>
          )}
          <Button
            variant="outline"
            size="sm"
            disabled={!!lockReason}
            aria-describedby={lockReason ? "edit-locked" : undefined}
            onClick={() => setEditBase(newest?.version ?? 1)}
          >
            Edit map
          </Button>
        </div>
      </div>
      <Map2d
        layout={layout.data.layout}
        rules={check?.rules}
        killZones={playtest?.kill_zones}
        selected={picked}
        onSelect={(id) => setPicked((now) => (now === id ? null : id))}
      />
      <MapLegend killZones={!!playtest} />
      {playtest ? (
        <BotsLine playtest={playtest} />
      ) : playtestOutOfDate && !layout.failed ? (
        <Problem
          title="Bot results are out of date"
          text="They were made for an earlier version of the map."
          onRetry={() => {
            layout.retry();
            results.playtest.retry();
          }}
        />
      ) : playtestFailed ? (
        <Problem
          title="Bot playtest failed"
          text="The bots could not test the map. It is shown without kill zones."
          onRetry={results.playtest.failed ? results.playtest.retry : undefined}
        />
      ) : (
        botsComing &&
        !layout.failed && (
          <div className="flex flex-col gap-2" role="status">
            <p className="text-sm text-muted-foreground">Waiting for the bots…</p>
            <Skeleton className="h-8 w-full" />
          </div>
        )
      )}
      {check ? (
        <RuleList
          check={check}
          picked={picked}
          onPick={(id) => setPicked((now) => (now === id ? null : id))}
        />
      ) : outOfDate && !layout.failed ? (
        <Problem
          title="Rule results are out of date"
          text="They were made for an earlier version of the map."
          onRetry={() => {
            layout.retry();
            results.check.retry();
          }}
        />
      ) : checkFailed ? (
        <Problem
          title="Rule check failed"
          text="The rules could not be checked. The map is shown without them."
          onRetry={results.check.failed ? results.check.retry : undefined}
        />
      ) : (
        !layout.failed && (
          <div className="flex flex-col gap-2" role="status">
            <p className="text-sm text-muted-foreground">Checking rules…</p>
            <Skeleton className="h-10 w-full" />
          </div>
        )
      )}
    </div>
  );
}
